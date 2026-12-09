#!/usr/bin/env python3
# =============================================================================
# VyperOS - Controle de fin de chaine (orchestrateur)
#
# Lance par le panneau KlipperScreen "Controle machine" (ou a la main) :
#   ~/klippy-env/bin/python controle_machine.py --mode production|diagnostic \
#       --serie 2026002559 --operateur "Nom" [--etapes id1,id2,...]
#
# - pilote les etapes par l'API Moonraker (http://127.0.0.1:7125)
# - ecrit son etat en continu dans /tmp/vyper_controle/etat.json (lu par l'ecran)
# - questions a l'operateur : etat["question"], reponse dans reponse.json
# - arret demande : fichier /tmp/vyper_controle/arret
# - rapport : ~/printer_data/config/controle/<serie>_<date>/ (rapport.json,
#   rapport.html, graphiques .svg, donnees de resonance .csv, image camera)
# - seuils : controle/seuils/defaut.json puis seuils/<modele>.json ; un seuil
#   absent (null) donne le verdict "a_definir"
# - textes : controle/libelles_fr.json (le code reste en ASCII)
# Ne modifie jamais printer.cfg ; l'accelerometre USB est active par un fichier
# temporaire dans ~/printer_data/config/controle/actif/ (retire a la fin).
# =============================================================================
import argparse
import base64
import glob
import json
import math
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.0"
MOONRAKER = os.environ.get("VYPER_MOONRAKER", "http://127.0.0.1:7125")
NGINX = os.environ.get("VYPER_NGINX", "http://127.0.0.1")
HOME = os.environ.get("VYPER_HOME", "/home/Volumic")
ICI = os.path.dirname(os.path.abspath(__file__))
RUN = os.environ.get("VYPER_RUN", "/tmp/vyper_controle")
F_ETAT = os.path.join(RUN, "etat.json")
F_REPONSE = os.path.join(RUN, "reponse.json")
F_ARRET = os.path.join(RUN, "arret")
F_PID = os.path.join(RUN, "pid")
CONFIG = os.path.join(HOME, "printer_data", "config")
RAPPORTS = os.path.join(CONFIG, "controle")
ACTIF = os.path.join(RAPPORTS, "actif")
F_IDENTITE = os.path.join(RAPPORTS, "identite.json")
KLIPPER = os.path.join(HOME, "klipper")
KLIPPY_PY = os.path.join(HOME, "klippy-env", "bin", "python")


class Arret(Exception):
    pass


class EtapeErreur(Exception):
    pass


# -----------------------------------------------------------------------------
# Outils
# -----------------------------------------------------------------------------
def vitesse(etat):
    # fan_generic : speed ; output_pin (ventilation alimentation) : value
    etat = etat or {}
    return etat.get("speed", etat.get("value"))


def lire_json(path, defaut=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return defaut


def ecrire_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def lire(path, defaut=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except Exception:
        return defaut


def arrondi(v, n=3):
    try:
        return round(float(v), n)
    except Exception:
        return v


# -----------------------------------------------------------------------------
# Moonraker
# -----------------------------------------------------------------------------
class Moonraker:
    def requete(self, methode, chemin, data=None, delai=30):
        url = MOONRAKER + chemin
        corps = None
        entetes = {}
        if data is not None:
            corps = json.dumps(data).encode()
            entetes["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=corps, headers=entetes, method=methode)
        try:
            with urllib.request.urlopen(req, timeout=delai) as r:
                return json.loads(r.read().decode() or "{}").get("result")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode()).get("error", {}).get("message", str(e))
            except Exception:
                msg = str(e)
            raise EtapeErreur(msg)
        except (urllib.error.URLError, socket.timeout, ConnectionError) as e:
            raise EtapeErreur("Moonraker : %s" % e)

    def get(self, chemin, delai=30):
        return self.requete("GET", chemin, delai=delai)

    def post(self, chemin, data=None, delai=30):
        return self.requete("POST", chemin, data=data or {}, delai=delai)

    def objets(self):
        return self.get("/printer/objects/list").get("objects", [])

    def etat(self, objets):
        # objets : {"nom": None (tout) ou ["attr", ...]}
        res = self.post("/printer/objects/query", {"objects": objets})
        return res.get("status", {})

    def info(self):
        return self.get("/printer/info")

    def dernier_temps(self):
        try:
            st = self.get("/server/gcode_store?count=1").get("gcode_store", [])
            return st[-1]["time"] if st else 0.0
        except Exception:
            return 0.0

    def reponses_depuis(self, t0):
        st = self.get("/server/gcode_store?count=400").get("gcode_store", [])
        return [x["message"] for x in st if x.get("time", 0) > t0 and x.get("type") == "response"]

    def gcode(self, script, delai=1800):
        """Execute un G-code (bloquant). Retourne la liste des lignes de reponse."""
        t0 = self.dernier_temps()
        self.post("/printer/gcode/script", {"script": script}, delai=delai)
        time.sleep(0.2)
        lignes = []
        for msg in self.reponses_depuis(t0):
            for l in msg.splitlines():
                l = l.strip()
                if l.startswith("// "):
                    l = l[3:]
                elif l.startswith("//"):
                    l = l[2:]
                lignes.append(l)
        return lignes

    def attendre_pret(self, delai=120):
        fin = time.time() + delai
        while time.time() < fin:
            try:
                if self.info().get("state") == "ready":
                    return True
            except Exception:
                pass
            time.sleep(2)
        return False


# -----------------------------------------------------------------------------
# Controle
# -----------------------------------------------------------------------------
class Controle:
    def __init__(self, args):
        self.args = args
        self.mr = Moonraker()
        self.lib = lire_json(os.path.join(ICI, "libelles_fr.json"), {}) or {}
        self.modeles = lire_json(os.path.join(ICI, "modeles.json"), {}) or {}
        self.debut = time.time()
        self.dossier = None
        self.images = []
        self.question_id = 0
        self.accel_actif = False
        self.etat = {
            "version": VERSION, "mode": args.mode, "serie": args.serie,
            "operateur": args.operateur, "debut": time.strftime("%d/%m/%Y %H:%M"),
            "etapes": [], "etape": None, "message": "", "question": None,
            "fini": False, "verdict": None, "rapport": None, "images": [],
            "pid": os.getpid(), "maj": time.time(),
        }
        self.mesures = {}      # cle -> mesure (pour le rapport)
        self.infos = {}        # informations brutes (rapport.json)

    # -- textes / etat --------------------------------------------------------
    def L(self, cle, **kw):
        txt = self.lib.get(cle, cle)
        try:
            return txt.format(**kw)
        except Exception:
            return txt

    def publier(self):
        self.etat["maj"] = time.time()
        self.etat["images"] = self.images
        ecrire_json(F_ETAT, self.etat)

    def message(self, cle, **kw):
        self.etat["message"] = self.L(cle, **kw)
        self.publier()

    def verifier_arret(self):
        if os.path.exists(F_ARRET):
            raise Arret()

    def dormir(self, s):
        fin = time.time() + s
        while time.time() < fin:
            self.verifier_arret()
            time.sleep(min(0.5, max(0.0, fin - time.time())))

    def question(self, cle, choix=("ok", "nok"), type_q="choix", attente=None, delai=None, **kw):
        """Pose une question a l'operateur. attente : fonction appelee chaque seconde,
        qui renvoie une valeur pour fermer la question automatiquement."""
        self.question_id += 1
        qid = self.question_id
        try:
            os.remove(F_REPONSE)
        except OSError:
            pass
        self.etat["question"] = {"id": qid, "type": type_q, "texte": self.L(cle, **kw),
                                 "choix": [{"id": c, "texte": self.L("choix_" + c)} for c in choix]}
        self.publier()
        fin = time.time() + delai if delai else None
        try:
            while True:
                self.verifier_arret()
                rep = lire_json(F_REPONSE)
                if rep and rep.get("id") == qid:
                    return rep.get("valeur")
                if attente:
                    v = attente()
                    if v is not None:
                        return v
                if fin and time.time() > fin:
                    return "delai"
                time.sleep(1)
        finally:
            self.etat["question"] = None
            self.publier()

    # -- seuils / mesures -----------------------------------------------------
    def charger_seuils(self):
        s = lire_json(os.path.join(ICI, "seuils", "defaut.json"), {}) or {}
        m = lire_json(os.path.join(ICI, "seuils", "%s.json" % self.modele["id"]), {}) or {}
        for k, v in m.items():
            if isinstance(v, dict) and isinstance(s.get(k), dict):
                s[k].update(v)
            else:
                s[k] = v
        self.seuils = s

    def juger(self, cle, valeur):
        s = self.seuils.get(cle)
        if valeur is None:
            return "erreur", ""
        if s is None or not isinstance(valeur, (int, float)) or isinstance(valeur, bool):
            return ("a_definir", "") if s is None else ("info", "")
        mn, mx = s.get("min"), s.get("max")
        amn, amx = s.get("alerte_min"), s.get("alerte_max")
        txt = []
        if mn is not None:
            txt.append(">= %s" % mn)
        if mx is not None:
            txt.append("<= %s" % mx)
        if mn is None and mx is None and amn is None and amx is None:
            return "a_definir", ""
        if (mn is not None and valeur < mn) or (mx is not None and valeur > mx):
            return "nok", " ".join(txt)
        if (amn is not None and valeur < amn) or (amx is not None and valeur > amx):
            return "attention", " ".join(txt)
        return "ok", " ".join(txt)

    def mesure(self, etape, cle, valeur, unite="", verdict=None, libelle=None, **kw):
        if verdict is None:
            verdict, seuil = self.juger(cle, valeur)
        else:
            seuil = ""
        m = {"cle": cle, "libelle": libelle or self.L(cle, **kw), "valeur": valeur,
             "unite": unite, "verdict": verdict, "seuil": seuil}
        etape["mesures"].append(m)
        self.mesures[cle] = m
        self.publier()
        return m

    def manuel(self, etape, cle, rep):
        v = {"ok": "ok", "nok": "nok", "ignorer": "ignore", "delai": "nok"}.get(rep, "nok")
        return self.mesure(etape, cle, self.L("rep_" + v), verdict=v)

    # -- machine --------------------------------------------------------------
    def detecter(self):
        self.objets = self.mr.objets()
        st = self.mr.etat({"configfile": ["settings", "warnings"], "toolhead": None,
                           "print_stats": ["state"], "gcode_macro VOLUMIC_Type": None})
        self.config = st.get("configfile", {}).get("settings", {})
        self.avertissements = st.get("configfile", {}).get("warnings", [])
        self.toolhead = st.get("toolhead", {})
        if st.get("print_stats", {}).get("state") in ("printing", "paused"):
            raise EtapeErreur(self.L("err_impression"))
        vt = st.get("gcode_macro VOLUMIC_Type", {}) or {}
        code = str(vt.get("machinetype", "")).split("#")[0].strip()
        self.modele = dict(self.modeles.get("defaut", {}))
        self.modele.update(self.modeles.get(code, {}))
        self.modele.setdefault("id", "inconnu")
        self.modele["code"] = code
        o = set(self.objets)
        cfg = self.config
        self.kin = cfg.get("printer", {}).get("kinematics", "")
        self.extrudeuses = sorted([x for x in o if re.match(r"^extruder\d*$", x)])
        self.chauffes = list(self.extrudeuses) + (["heater_bed"] if "heater_bed" in o else [])
        self.capteurs_temp = [x for x in o if x.startswith(("temperature_sensor ", "temperature_host "))]
        self.tmcs = [x for x in o if x.startswith("tmc")]
        self.capteurs_fil = [x for x in o if x.startswith(("filament_switch_sensor ", "filament_motion_sensor "))]
        self.ventilos = [x for x in o if x.split(" ")[0] in ("fan", "fan_generic", "heater_fan", "controller_fan", "temperature_fan")]
        if "output_pin _Alimentation" in o:  # ventilation alimentation (output_pin depuis 2026-11-19)
            self.ventilos.append("output_pin _Alimentation")
        self.sonde = "probe" in o or "bltouch" in o
        self.nivellement = "quad_gantry_level" if "quad_gantry_level" in o else ("z_tilt" if "z_tilt" in o else None)
        self.double = "dual_carriage" in o
        self.accel_integre = any(k.split(" ")[0] in ("adxl345", "lis2dw", "lis3dh", "mpu9250", "icm20948") for k in cfg)
        self.accel_usb = self.trouver_accel_usb() if not self.accel_integre else None
        self.infos["modele"] = self.modele
        self.infos["cinematique"] = self.kin

    def trouver_accel_usb(self):
        """Accelerometre USB des VOLUMIC : ligne '#[include .volumic/accelerometer/....cfg]'
        laissee en commentaire dans printer.cfg."""
        txt = lire(os.path.join(CONFIG, "printer.cfg"), "") or ""
        m = re.search(r"^\s*#\s*\[include\s+(\.volumic/accelerometer/[^\]\s]+\.cfg)\]", txt, re.M)
        if not m:
            return None
        chemin = os.path.join(CONFIG, m.group(1))
        contenu = lire(chemin, "") or ""
        s = re.search(r"^\s*serial:\s*(\S+)", contenu, re.M)
        return {"fichier": m.group(1), "serial": s.group(1) if s else None}

    def g(self, script, delai=1800):
        self.verifier_arret()
        return self.mr.gcode(script, delai=delai)

    def nom_h(self, h):
        if h == "heater_bed":
            return self.L("nom_lit")
        if h.startswith("extruder"):
            n = h[len("extruder"):]
            return self.L("nom_tete", n=int(n) + 1 if n else 1)
        return h

    def macro_existe(self, nom):
        return ("gcode_macro %s" % nom) in self.objets

    def palpeur(self, actif):
        nom = self.modele.get("palpeur_on" if actif else "palpeur_off")
        if nom and self.macro_existe(nom):
            self.g(nom)

    def origine(self, axes=""):
        self.g(("G28 %s" % axes).strip(), delai=600)

    def axe_limites(self):
        th = self.mr.etat({"toolhead": ["axis_minimum", "axis_maximum", "max_velocity", "max_accel", "homed_axes"]})["toolhead"]
        return th

    def position_mcu(self):
        for l in self.g("GET_POSITION"):
            if l.startswith("mcu:"):
                return {k: int(v) for k, v in re.findall(r"(\S+):(-?\d+)", l[4:])}
        return {}

    def pas_mm(self, stepper):
        s = self.config.get(stepper, {})
        try:
            rd = float(s.get("rotation_distance"))
            fs = float(s.get("full_steps_per_rotation", 200))
            ms = float(s.get("microsteps", 16))
            return rd / (fs * ms)
        except Exception:
            return None

    # -- deroulement ----------------------------------------------------------
    ETAPES = [
        ("identite", "auto", ("production", "diagnostic")),
        ("plateau", "manuel", ("production",)),
        ("systeme", "auto", ("production", "diagnostic")),
        ("temperatures", "auto", ("production", "diagnostic")),
        ("camera", "auto", ("production", "diagnostic")),
        ("ecran", "manuel", ("production",)),
        ("son_led", "manuel", ("production",)),
        ("usb", "manuel", ("production",)),
        ("porte", "manuel", ("production",)),
        ("origines", "mouvement", ("production", "diagnostic")),
        ("pas_perdus", "mouvement", ("production",)),
        ("nivellement", "mouvement", ("production", "diagnostic")),
        ("sonde", "mouvement", ("production", "diagnostic")),
        ("maillage", "mouvement", ("production", "diagnostic")),
        ("resonances", "mouvement", ("production", "diagnostic")),
        ("tmc", "auto", ("production", "diagnostic")),
        ("chauffe", "chauffe", ("production", "diagnostic")),
        ("ventilateurs", "manuel", ("production", "diagnostic")),
        ("extrusion", "manuel", ("production",)),
        ("arret_urgence", "manuel", ("production",)),
        ("visuel", "manuel", ("production",)),
        ("vqcp", "impression", ("production",)),
        ("remise_zero", "manuel", ("production",)),
    ]

    def lancer(self):
        os.makedirs(RUN, exist_ok=True)
        os.makedirs(RAPPORTS, exist_ok=True)
        for f in (F_ARRET, F_REPONSE):
            try:
                os.remove(f)
            except OSError:
                pass
        with open(F_PID, "w") as fh:
            fh.write(str(os.getpid()))
        choix = None
        if self.args.etapes:
            choix = [x.strip() for x in self.args.etapes.split(",") if x.strip()]
        for eid, genre, modes in self.ETAPES:
            if (choix and eid in choix) or (not choix and self.args.mode in modes):
                self.etat["etapes"].append({"id": eid, "titre": self.L("etape_" + eid), "genre": genre,
                                            "etat": "attente", "mesures": [], "note": ""})
        self.publier()
        stamp = time.strftime("%Y%m%d-%H%M")
        serie = re.sub(r"[^A-Za-z0-9_-]", "_", self.args.serie or "sans_serie")
        self.dossier = os.path.join(RAPPORTS, "%s_%s" % (serie, stamp))
        os.makedirs(self.dossier, exist_ok=True)
        self.etat["rapport"] = self.dossier
        arret = False
        try:
            self.message("msg_detection")
            self.nettoyer_actif(redemarrer=True)
            self.detecter()
            self.charger_seuils()
            for etape in self.etat["etapes"]:
                self.verifier_arret()
                self.etat["etape"] = etape["id"]
                etape["etat"] = "en_cours"
                self.message("msg_etape", titre=etape["titre"])
                fn = getattr(self, "e_" + etape["id"])
                try:
                    r = fn(etape)
                    if r == "ignore":
                        etape["etat"] = "ignore"
                    else:
                        etape["etat"] = self.bilan(etape["mesures"])
                except Arret:
                    raise
                except EtapeErreur as e:
                    etape["etat"] = "erreur"
                    etape["note"] = str(e)
                except Exception as e:
                    etape["etat"] = "erreur"
                    etape["note"] = "%s: %s" % (type(e).__name__, e)
                    self.infos.setdefault("traces", []).append(traceback.format_exc())
                self.publier()
        except Arret:
            arret = True
            self.etat["message"] = self.L("msg_arret")
            for etape in self.etat["etapes"]:
                if etape["etat"] in ("attente", "en_cours"):
                    etape["etat"] = "ignore"
        except Exception as e:
            self.etat["message"] = "%s : %s" % (self.L("msg_erreur"), e)
            self.infos.setdefault("traces", []).append(traceback.format_exc())
        finally:
            self.finir(arret)

    def bilan(self, mesures):
        v = [m["verdict"] for m in mesures]
        if not v:
            return "ok"
        for x in ("erreur", "nok", "attention", "a_definir"):
            if x in v:
                return x
        return "ok"

    def finir(self, arret):
        try:
            self.message("msg_fin")
            self.mr.gcode("TURN_OFF_HEATERS\nM107", delai=60)
            try:
                self.mr.gcode("M84", delai=60)
            except Exception:
                pass
        except Exception:
            pass
        try:
            self.nettoyer_actif(redemarrer=self.accel_actif)
        except Exception:
            pass
        etats = [e["etat"] for e in self.etat["etapes"]]
        if arret:
            verdict = "interrompu"
        elif "nok" in etats or "erreur" in etats:
            verdict = "non_conforme"
        elif "attention" in etats:
            verdict = "a_verifier"
        elif "a_definir" in etats:
            verdict = "seuils_a_definir"
        else:
            verdict = "conforme"
        self.etat["verdict"] = verdict
        self.etat["duree_min"] = round((time.time() - self.debut) / 60.0, 1)
        try:
            self.ecrire_rapport()
        except Exception as e:
            self.infos.setdefault("traces", []).append(traceback.format_exc())
            self.etat["message"] = "%s : %s" % (self.L("msg_erreur_rapport"), e)
        self.etat["fini"] = True
        if not arret:
            self.etat["message"] = self.L("verdict_" + verdict)
        self.publier()
        try:
            os.remove(F_PID)
        except OSError:
            pass

    # -- accelerometre USB ----------------------------------------------------
    def nettoyer_actif(self, redemarrer=False):
        fichiers = glob.glob(os.path.join(ACTIF, "*.cfg"))
        for f in fichiers:
            os.remove(f)
        if fichiers and redemarrer:
            self.mr.post("/printer/firmware_restart")
            time.sleep(3)
            self.mr.attendre_pret(180)
        self.accel_actif = False

    def activer_accel(self, etape):
        if self.accel_integre:
            return True
        a = self.accel_usb
        if not a or not a.get("serial"):
            etape["note"] = self.L("note_pas_accel")
            return False
        if not os.path.exists(a["serial"]):
            rep = self.question("q_brancher_accel", choix=("ignorer",),
                                attente=lambda: "ok" if os.path.exists(a["serial"]) else None)
            if rep != "ok":
                return False
        os.makedirs(ACTIF, exist_ok=True)
        with open(os.path.join(ACTIF, "accelerometre.cfg"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# VyperOS controle : accelerometre active pendant le controle (retire a la fin)\n")
            fh.write("[include ../../%s]\n" % a["fichier"])
        self.accel_actif = True
        self.message("msg_redemarrage")
        self.mr.post("/printer/firmware_restart")
        time.sleep(3)
        if not self.mr.attendre_pret(180):
            raise EtapeErreur(self.L("err_redemarrage"))
        self.objets = self.mr.objets()
        self.config = self.mr.etat({"configfile": ["settings"]})["configfile"]["settings"]
        self.origine()
        return True

    # =========================================================================
    # Etapes
    # =========================================================================
    def e_identite(self, etape):
        info = self.mr.info()
        ident = lire_json(F_IDENTITE, {}) or {}
        if self.args.serie:
            ident["serie"] = self.args.serie
        ident["modele"] = self.modele.get("erp", self.modele["id"])
        ident.setdefault("premier_controle", time.strftime("%d/%m/%Y %H:%M"))
        ident["dernier_controle"] = time.strftime("%d/%m/%Y %H:%M")
        ecrire_json(F_IDENTITE, ident)
        self.mesure(etape, "id_serie", self.args.serie or "-", verdict="ok" if self.args.serie else "attention")
        self.mesure(etape, "id_modele", ident["modele"], verdict="info")
        self.mesure(etape, "id_operateur", self.args.operateur or "-", verdict="info")
        self.mesure(etape, "id_hote", socket.gethostname(), verdict="info")
        for itf in sorted(os.listdir("/sys/class/net")):
            if itf == "lo" or not os.path.exists("/sys/class/net/%s/device" % itf):
                continue
            mac = lire("/sys/class/net/%s/address" % itf)
            if mac:
                self.mesure(etape, "id_mac_" + itf, mac, verdict="info", libelle=self.L("id_mac", itf=itf))
        mcus = sorted(os.listdir("/dev/serial/by-id")) if os.path.isdir("/dev/serial/by-id") else []
        self.infos["mcu_serie"] = mcus
        self.mesure(etape, "id_mcu", ", ".join(mcus) or "-", verdict="info")
        self.mesure(etape, "id_klipper", info.get("software_version"), verdict="info")
        try:
            vi = self.mr.get("/machine/update/status?refresh=false").get("version_info", {})
            for nom in ("configurations", "KlipperScreen", "moonraker", "mainsail"):
                if nom in vi:
                    v = vi[nom].get("version") or vi[nom].get("full_version_string") or ""
                    self.mesure(etape, "id_version_" + nom, v, verdict="info", libelle=self.L("id_version", nom=nom))
            self.infos["versions"] = {k: v.get("version") for k, v in vi.items() if isinstance(v, dict)}
        except Exception:
            pass
        self.mesure(etape, "id_noyau", os.uname().release, verdict="info")
        # Etiquette du numero de serie (douchette ou clavier) comparee au numero du controle
        if self.args.mode == "production":
            rep = self.question("q_etiquette", choix=("ignorer",), type_q="saisie")
            if rep in ("ignorer", "delai", None):
                self.mesure(etape, "id_etiquette", self.L("rep_ignore"), verdict="ignore")
            else:
                lu = str(rep).strip()
                self.mesure(etape, "id_etiquette", lu, verdict="ok" if lu and lu == (self.args.serie or "") else "nok")

    def e_plateau(self, etape):
        self.manuel(etape, "plateau_pei", self.question("q_plateau"))

    def e_systeme(self, etape):
        ps = self.mr.get("/machine/proc_stats")
        t = ps.get("cpu_temp")
        if t is not None:
            self.mesure(etape, "sys_temp_cpu", arrondi(t, 1), "C")
        thr = ps.get("throttled_state", {}) or {}
        if thr.get("flags"):
            self.mesure(etape, "sys_throttle", ", ".join(thr["flags"]), verdict="nok")
        du = shutil.disk_usage("/")
        self.mesure(etape, "sys_disque_libre", arrondi(du.free / 1e9, 2), "Go")
        self.mesure(etape, "sys_disque_pct", arrondi(100.0 * du.used / du.total, 1), "%")
        mem = ps.get("system_memory", {}) or {}
        if mem.get("total"):
            self.mesure(etape, "sys_memoire_libre", arrondi(mem.get("available", 0) / 1024.0, 0), "Mo")
        # Stockage : usure eMMC (JEDEC : 0x01 = 0-10 %, ..., 0x0B = depasse)
        for dev in sorted(glob.glob("/sys/block/mmcblk[0-9]")):
            d = os.path.basename(dev)
            typ = lire(dev + "/device/type", "")
            nom = lire(dev + "/device/name", "")
            taille = int(lire(dev + "/size", "0") or 0) * 512 / 1e9
            self.mesure(etape, "sys_stockage_" + d, "%s %s %.1f Go" % (typ, nom, taille), verdict="info",
                        libelle=self.L("sys_stockage", dev=d))
            lt = lire(dev + "/device/life_time")
            if lt:
                vals = [int(x, 16) for x in lt.split()]
                usure = max(vals) * 10
                self.mesure(etape, "sys_usure_" + d, usure, "%", libelle=self.L("sys_usure", dev=d))
                self.seuils.setdefault("sys_usure_" + d, self.seuils.get("sys_usure"))
        # Reseau
        for itf in ("eth0", "end0", "end1"):
            if os.path.exists("/sys/class/net/%s" % itf):
                carrier = lire("/sys/class/net/%s/carrier" % itf, "0")
                vit = lire("/sys/class/net/%s/speed" % itf) if carrier == "1" else None
                self.mesure(etape, "sys_eth_vitesse", int(vit) if vit and vit.lstrip("-").isdigit() else 0, "Mb/s",
                            verdict=None if carrier == "1" else "info")
                break
        wl = lire("/proc/net/wireless", "") or ""
        for l in wl.splitlines()[2:]:
            p = l.split()
            if len(p) > 3:
                try:
                    niv = int(float(p[3].rstrip(".")))
                except ValueError:
                    continue
                if niv != 0:
                    self.mesure(etape, "sys_wifi_signal", niv, "dBm")
        # Horloge (date et heure synchronisees par NTP)
        try:
            out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "-p", "Timezone"],
                                 capture_output=True, text=True, timeout=10).stdout
            v = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
            self.mesure(etape, "sys_heure", "%s (%s)" % (time.strftime("%d/%m/%Y %H:%M"), v.get("Timezone", "")),
                        verdict="ok" if v.get("NTPSynchronized") == "yes" else "attention")
        except Exception:
            pass
        # Cartes de commande
        mcus = [x for x in self.objets if x == "mcu" or x.startswith("mcu ")]
        st = self.mr.etat({m: None for m in mcus})
        hote = self.mr.info().get("software_version", "")
        for m in mcus:
            s = st.get(m, {})
            nom = m.replace("mcu ", "") if m != "mcu" else "mcu"
            ver = s.get("mcu_version", "")
            self.mesure(etape, "sys_mcu_version_" + nom, ver, verdict="ok" if ver == hote else "attention",
                        libelle=self.L("sys_mcu_version", mcu=nom))
            ls = s.get("last_stats", {}) or {}
            for cle, champ, unite, fac in (("charge", "mcu_awake", "%", 100.0), ("retrans", "bytes_retransmit", "o", 1.0),
                                           ("invalides", "bytes_invalid", "o", 1.0), ("srtt", "srtt", "ms", 1000.0)):
                if champ in ls:
                    k = "sys_mcu_%s_%s" % (cle, nom)
                    self.seuils.setdefault(k, self.seuils.get("sys_mcu_" + cle))
                    self.mesure(etape, k, arrondi(float(ls[champ]) * fac, 3), unite,
                                libelle=self.L("sys_mcu_" + cle, mcu=nom))
        if self.avertissements:
            self.mesure(etape, "sys_klipper_avert", len(self.avertissements), verdict="attention")
            self.infos["avertissements_klipper"] = self.avertissements

    def e_temperatures(self, etape):
        objs = self.capteurs_temp + self.chauffes
        st = self.mr.etat({o: ["temperature", "target"] for o in objs})
        vals = {}
        for o in objs:
            t = (st.get(o) or {}).get("temperature")
            if t is not None:
                vals[o] = float(t)
        if any(v > 45 for k, v in vals.items() if k in self.chauffes):
            etape["note"] = self.L("note_machine_chaude")
        froids = {k: v for k, v in vals.items() if not k.startswith("temperature_host") and "mcu" not in k.lower()
                  and "cpu" not in k.lower()}
        med = statistics.median(froids.values()) if froids else None
        for o, v in sorted(vals.items()):
            nom = o.split(" ", 1)[-1]
            self.mesure(etape, "temp_" + nom, arrondi(v, 1), "C", verdict="info", libelle=self.L("temp_capteur", nom=nom))
        if med is not None:
            ecart = max(abs(v - med) for v in froids.values())
            self.mesure(etape, "temp_ecart_ambiante", arrondi(ecart, 1), "C")
            hors = [k.split(" ", 1)[-1] for k, v in froids.items() if v < -5 or v > 80]
            if hors:
                self.mesure(etape, "temp_hors_plage", ", ".join(hors), verdict="nok")
        self.verifier_sondes(etape)

    def verifier_sondes(self, etape):
        """Chaque tete chauffee seule : c'est sa sonde de protection qui doit monter le plus (sondes non inversees)."""
        attendu = self.modele.get("sondes_tetes", {}) or {}
        couples = [(h, s) for h, s in sorted(attendu.items())
                   if h in self.extrudeuses and ("temperature_sensor " + s) in self.objets]
        if not couples:
            return
        capt = [c for c in self.capteurs_temp if c.startswith("temperature_sensor ")]
        cible = float(self.seuils.get("_sondes_cible", 150) or 150)

        def lire_capt():
            st = self.mr.etat({c: ["temperature"] for c in capt})
            return {c: float((st.get(c) or {}).get("temperature") or 0) for c in capt}
        for h, s in couples:
            self.message("msg_sondes", h=self.nom_h(h))
            t0 = lire_capt()
            self.g("SET_HEATER_TEMPERATURE HEATER=%s TARGET=%.0f" % (h, cible))
            try:
                fin = time.time() + float(self.seuils.get("_sondes_duree", 120) or 120)
                while time.time() < fin:
                    self.dormir(2)
                    if float(self.mr.etat({h: ["temperature"]})[h]["temperature"]) >= cible - 2:
                        break
                self.dormir(float(self.seuils.get("_sondes_attente", 20) or 20))
                t1 = lire_capt()
            finally:
                self.g("SET_HEATER_TEMPERATURE HEATER=%s TARGET=0" % h)
            hausses = {c.split(" ", 1)[1]: round(t1[c] - t0[c], 1) for c in capt if c in t0 and c in t1}
            self.infos.setdefault("sondes_tetes", {})[h] = hausses
            meilleur = max(hausses, key=hausses.get) if hausses else ""
            ok = meilleur == s and hausses.get(s, 0) >= float(self.seuils.get("_sondes_hausse_min", 1) or 1)
            self.mesure(etape, "sonde_tete_" + h, "%s +%.1f C" % (meilleur, hausses.get(meilleur, 0)),
                        verdict="ok" if ok else "nok", libelle=self.L("sonde_tete", h=self.nom_h(h), s=s))

    def e_camera(self, etape):
        try:
            cams = self.mr.get("/server/webcams/list").get("webcams", [])
        except Exception:
            cams = []
        if not cams:
            self.mesure(etape, "cam_presente", self.L("rep_absent"), verdict="attention")
            return
        for i, c in enumerate(cams):
            url = c.get("snapshot_url", "")
            if url.startswith("/"):
                url = NGINX + url
            try:
                with urllib.request.urlopen(url, timeout=10) as r:
                    img = r.read()
                nom = "camera_%d.jpg" % i
                with open(os.path.join(self.dossier, nom), "wb") as fh:
                    fh.write(img)
                self.images.append(os.path.join(self.dossier, nom))
                self.mesure(etape, "cam_image_%d" % i, "%s (%d ko)" % (c.get("name", ""), len(img) // 1024), verdict="ok",
                            libelle=self.L("cam_image"))
            except Exception as e:
                self.mesure(etape, "cam_image_%d" % i, str(e), verdict="nok", libelle=self.L("cam_image"))
            base = c.get("snapshot_url", "").split("?")[0]
            if base:
                try:
                    with urllib.request.urlopen(NGINX + base.rstrip("/") + "/state", timeout=5) as r:
                        etat = json.loads(r.read().decode())
                    src = etat.get("result", {}).get("source", {})
                    if "captured_fps" in src:
                        self.mesure(etape, "cam_ips", src["captured_fps"], "i/s")
                    if src.get("resolution"):
                        self.mesure(etape, "cam_resolution", "%sx%s" % (src["resolution"].get("width"), src["resolution"].get("height")),
                                    verdict="info")
                except Exception:
                    pass

    def e_ecran(self, etape):
        rep = self.question("q_mire", choix=("ignorer",), type_q="mire")
        if isinstance(rep, dict):
            self.mesure(etape, "ecran_cibles", rep.get("touches", 0), "/%d" % rep.get("total", 5),
                        verdict="ok" if rep.get("touches") == rep.get("total") else "nok")
            self.mesure(etape, "ecran_erreurs", rep.get("erreurs", 0))
        else:
            return "ignore"

    def e_son_led(self, etape):
        def bip():
            # Sortie audio de la machine (pas de buzzer) : son de demarrage
            for cmd in (["bash", "/etc/scripts/start.sh"],
                        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "/etc/scripts/mp3/start.mp3"]):
                if os.path.exists(cmd[-1]) and shutil.which(cmd[0]):
                    try:
                        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         env=dict(os.environ, AUDIODRIVER="alsa"))
                        return
                    except Exception:
                        pass
            if self.macro_existe("M300"):
                self.g("M300")
        bip()
        self.manuel(etape, "son_bip", self._rejouer("q_bip", bip))
        led_on = self.modele.get("led_on", [])
        if led_on:
            # Eclairage verifie par la camera : image LEDs eteintes puis allumees, ecart de luminosite.
            # Ecart suffisant -> conforme sans question ; sinon (ou sans camera) question a l'operateur.
            auto = False
            eteint = self.modele.get("led_eteint", [])
            if eteint:
                for cmd in eteint:
                    self.g(cmd)
                self.dormir(1.5)
                l0 = [self.luminance(i) for i in self.photos()]
                for cmd in self.modele.get("led_off", []):
                    self.g(cmd)
                self.dormir(1.5)
                l1 = [self.luminance(i) for i in self.photos()]
                ecarts = [int(b) - int(a) for a, b in zip(l0, l1) if a is not None and b is not None]
                if ecarts:
                    ecart = max(ecarts)  # camera la mieux placee pour voir l'eclairage
                    self.mesure(etape, "led_camera", ecart, "/255", verdict="info")
                    if ecart >= float(self.seuils.get("_led_camera_min", 10) or 10):
                        self.mesure(etape, "led", self.L("rep_ok"), verdict="ok", libelle=self.L("led_auto"))
                        auto = True
            if not auto:
                def allumer():
                    for cmd in led_on:
                        self.g(cmd)
                allumer()
                self.manuel(etape, "led", self._rejouer("q_led", allumer))
            for cmd in self.modele.get("led_off", []):
                self.g(cmd)

    def photos(self):
        """Une image JPEG par camera (None pour une camera qui ne repond pas)."""
        try:
            cams = self.mr.get("/server/webcams/list").get("webcams", [])
        except Exception:
            return []
        images = []
        for c in cams:
            url = c.get("snapshot_url", "")
            if url.startswith("/"):
                url = NGINX + url
            img = None
            if url:
                try:
                    sep = "&" if "?" in url else "?"
                    with urllib.request.urlopen(url + sep + "t=%d" % int(time.time() * 1000), timeout=10) as r:
                        img = r.read()
                except Exception:
                    pass
            images.append(img)
        return images

    def luminance(self, img):
        """Luminosite moyenne (0-255) d'une image JPEG, par ffmpeg (None si impossible)."""
        ffmpeg = shutil.which("ffmpeg")
        if not img or not ffmpeg:
            return None
        try:
            p = subprocess.run([ffmpeg, "-loglevel", "error", "-i", "pipe:0", "-vf", "scale=1:1:flags=area",
                                "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"], input=img, capture_output=True, timeout=30)
            return p.stdout[0] if p.returncode == 0 and p.stdout else None
        except Exception:
            return None

    def _rejouer(self, cle, action):
        while True:
            rep = self.question(cle, choix=("ok", "nok", "rejouer"))
            if rep != "rejouer":
                return rep
            action()

    def e_usb(self, etape):
        def cle_usb():
            for p in glob.glob("/dev/disk/by-id/usb-*-part*"):
                return os.path.basename(p)
            return None
        avant = cle_usb()
        if avant:
            self.mesure(etape, "usb_cle", avant, verdict="ok")
            return
        rep = self.question("q_usb", choix=("ignorer",), attente=cle_usb, delai=180)
        if rep in ("ignorer",):
            return "ignore"
        if rep == "delai":
            self.mesure(etape, "usb_cle", self.L("rep_absent"), verdict="nok")
        else:
            self.mesure(etape, "usb_cle", rep, verdict="ok")

    def e_origines(self, etape):
        self.message("msg_origine")
        t0 = time.time()
        self.origine()
        self.mesure(etape, "orig_duree", arrondi(time.time() - t0, 1), "s")
        lim = self.axe_limites()
        zsur = min(10.0, float(lim["axis_maximum"][2]) - 1)
        self.g("G90\nG1 Z%.1f F600" % zsur)
        n = int(self.seuils.get("_origines_repetitions", 5) or 5)
        positions = []
        for i in range(n):
            self.message("msg_origine_n", n=i + 1, total=n)
            self.origine("X Y")
            positions.append(self.position_mcu())
        self.infos["origines_mcu"] = positions
        steppers = [s for s in positions[0] if not s.startswith("stepper_z") and s != "extruder"]
        for s in steppers:
            vals = [p.get(s, 0) for p in positions]
            ecart = max(vals) - min(vals)
            mm = self.pas_mm(s)
            k = "orig_repet_" + s
            self.seuils.setdefault(k, self.seuils.get("orig_repet"))
            self.mesure(etape, k, arrondi(ecart * mm, 4) if mm else ecart, "mm" if mm else "pas",
                        libelle=self.L("orig_repet", s=s))

    def e_pas_perdus(self, etape):
        lim = self.axe_limites()
        if "x" not in lim.get("homed_axes", "") or "y" not in lim.get("homed_axes", ""):
            self.origine()
        self.origine("X Y")
        p0 = self.position_mcu()
        mn, mx = lim["axis_minimum"], lim["axis_maximum"]
        marge = float(self.seuils.get("_stress_marge", 0.1) or 0.1)
        x0 = mn[0] + (mx[0] - mn[0]) * marge
        x1 = mx[0] - (mx[0] - mn[0]) * marge
        y0 = mn[1] + (mx[1] - mn[1]) * marge
        y1 = mx[1] - (mx[1] - mn[1]) * marge
        v = float(lim["max_velocity"]) * 60.0
        cycles = int(self.seuils.get("_stress_cycles", 10) or 10)
        self.message("msg_stress", v=int(lim["max_velocity"]), a=int(lim["max_accel"]))
        motif = ["G1 X%.1f Y%.1f F%d" % (x0, y0, v), "G1 X%.1f Y%.1f F%d" % (x1, y1, v),
                 "G1 X%.1f Y%.1f F%d" % (x0, y1, v), "G1 X%.1f Y%.1f F%d" % (x1, y0, v),
                 "G1 X%.1f Y%.1f F%d" % (x0, y0, v), "G1 X%.1f Y%.1f F%d" % (x1, y0, v),
                 "G1 X%.1f Y%.1f F%d" % (x1, y1, v), "G1 X%.1f Y%.1f F%d" % (x0, y1, v)]
        t0 = time.time()
        for i in range(cycles):
            self.g("G90\n" + "\n".join(motif) + "\nM400", delai=600)
        self.mesure(etape, "stress_duree", arrondi(time.time() - t0, 1), "s", verdict="info")
        self.origine("X Y")
        p1 = self.position_mcu()
        self.infos["pas_perdus_mcu"] = {"avant": p0, "apres": p1}
        for s in p0:
            if s.startswith("stepper_z") or s == "extruder":
                continue
            d = abs(p1.get(s, 0) - p0[s])
            mm = self.pas_mm(s)
            k = "stress_ecart_" + s
            self.seuils.setdefault(k, self.seuils.get("stress_ecart"))
            self.mesure(etape, k, arrondi(d * mm, 4) if mm else d, "mm" if mm else "pas", libelle=self.L("stress_ecart", s=s))

    def e_nivellement(self, etape):
        if not self.nivellement:
            return "ignore"
        self.palpeur(True)
        cmd = "QUAD_GANTRY_LEVEL" if self.nivellement == "quad_gantry_level" else "Z_TILT_ADJUST"
        t0 = time.time()
        lignes = self.g(cmd, delai=900)
        self.palpeur(False)
        self.mesure(etape, "niv_duree", arrondi(time.time() - t0, 1), "s", verdict="info")
        premiers = []
        for i, l in enumerate(lignes):
            if l.startswith("Making the following Z adjustments"):
                for l2 in lignes[i + 1:]:
                    m = re.match(r"(\S+)\s*=\s*(-?[\d.]+)", l2)
                    if not m:
                        break
                    premiers.append((m.group(1), float(m.group(2))))
                break
        if premiers:
            self.mesure(etape, "niv_correction_initiale", arrondi(max(abs(v) for _, v in premiers), 3), "mm")
            self.infos["nivellement_initial"] = premiers
        essais = re.findall(r"Retries: (\d+)/(\d+) Probed points range: ([\d.]+)", "\n".join(lignes))
        if essais:
            self.mesure(etape, "niv_passes", int(essais[-1][0]) + 1, "")
            self.mesure(etape, "niv_ecart_final", arrondi(float(essais[-1][2]), 4), "mm")
        self.origine("Z")

    def e_sonde(self, etape):
        if not self.sonde:
            return "ignore"
        lim = self.axe_limites()
        if lim.get("homed_axes", "") != "xyz":
            self.origine()
        cx = (lim["axis_minimum"][0] + lim["axis_maximum"][0]) / 2.0
        cy = (lim["axis_minimum"][1] + lim["axis_maximum"][1]) / 2.0
        po = self.config.get("probe", {}) or self.config.get("bltouch", {}) or {}
        cx -= float(po.get("x_offset", 0))
        cy -= float(po.get("y_offset", 0))
        self.g("G90\nG1 Z10 F600\nG1 X%.1f Y%.1f F6000" % (cx, cy))
        self.palpeur(True)
        n = int(self.seuils.get("_sonde_mesures", 10) or 10)
        lignes = self.g("PROBE_ACCURACY SAMPLES=%d" % n, delai=600)
        self.palpeur(False)
        txt = "\n".join(lignes)
        m = re.search(r"range ([\d.]+).*?standard deviation ([\d.]+)", txt, re.S)
        if not m:
            raise EtapeErreur(self.L("err_lecture", quoi="PROBE_ACCURACY"))
        self.mesure(etape, "sonde_etendue", arrondi(float(m.group(1)), 4), "mm")
        self.mesure(etape, "sonde_ecart_type", arrondi(float(m.group(2)), 5), "mm")
        oz = re.search(r"average ([\d.]+)", txt)
        if oz:
            self.mesure(etape, "sonde_moyenne", arrondi(float(oz.group(1)), 4), "mm", verdict="info")

    def e_maillage(self, etape):
        if not self.sonde or "bed_mesh" not in self.objets:
            return "ignore"
        lim = self.axe_limites()
        if lim.get("homed_axes", "") != "xyz":
            self.origine()
        self.palpeur(True)
        t0 = time.time()
        self.g("BED_MESH_CALIBRATE PROFILE=controle_vyperos", delai=1800)
        self.palpeur(False)
        self.mesure(etape, "mesh_duree", arrondi(time.time() - t0, 1), "s", verdict="info")
        bm = self.mr.etat({"bed_mesh": None})["bed_mesh"]
        mat = bm.get("probed_matrix") or []
        pts = [v for ligne in mat for v in ligne]
        if not pts:
            raise EtapeErreur(self.L("err_lecture", quoi="bed_mesh"))
        self.infos["maillage"] = {"probed_matrix": mat, "mesh_min": bm.get("mesh_min"), "mesh_max": bm.get("mesh_max")}
        self.mesure(etape, "mesh_etendue", arrondi(max(pts) - min(pts), 4), "mm")
        self.mesure(etape, "mesh_ecart_type", arrondi(statistics.pstdev(pts), 4), "mm")
        self.mesure(etape, "mesh_points", len(pts), "", verdict="info")
        f = os.path.join(self.dossier, "maillage.svg")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(svg_maillage(mat, self.L("graph_maillage")))
        self.images.append(f)
        profils = (bm.get("profiles") or {})
        if "default" in profils:
            self.g("BED_MESH_PROFILE LOAD=default")

    def e_resonances(self, etape):
        if not self.accel_integre and not self.accel_usb:
            etape["note"] = self.L("note_pas_accel")
            return "ignore"
        if not self.activer_accel(etape):
            return "ignore"
        lim = self.axe_limites()
        if lim.get("homed_axes", "") != "xyz":
            self.origine()
        if self.double:
            # IDRE : accelerometre sur la tete T0
            self.g("SET_DUAL_CARRIAGE CARRIAGE=0 MODE=PRIMARY")
        lignes = self.g("MEASURE_AXES_NOISE", delai=120)
        m = re.search(r"Axes noise for \S+ accelerometer: ([\d.]+) \(x\), ([\d.]+) \(y\), ([\d.]+) \(z\)", "\n".join(lignes))
        if m:
            for i, ax in enumerate("xyz"):
                self.mesure(etape, "accel_bruit_" + ax, arrondi(float(m.group(i + 1)), 2), "")
        axes = [("x", "X"), ("y", "Y")]
        if self.kin == "corexy":
            axes += [("a", "1,1"), ("b", "1,-1")]
        courbes = {}
        for cle, axe in axes:
            self.message("msg_resonance", axe=axe)
            lignes = self.g("TEST_RESONANCES AXIS=%s OUTPUT=resonances NAME=controle" % axe, delai=1200)
            fichier = None
            for l in lignes:
                mm = re.search(r"written to (\S+\.csv)", l)
                if mm:
                    fichier = mm.group(1)
            if not fichier or not os.path.exists(fichier):
                raise EtapeErreur(self.L("err_lecture", quoi="TEST_RESONANCES " + axe))
            dest = os.path.join(self.dossier, "resonances_%s.csv" % cle)
            shutil.copy(fichier, dest)
            freq, psd = lire_psd(dest)
            courbes[cle] = (freq, psd)
            pic, amort = pic_amortissement(freq, psd)
            if cle in ("x", "y"):
                self.mesure(etape, "res_%s_pic" % cle, arrondi(pic, 1), "Hz", libelle=self.L("res_pic", axe=axe))
                if amort is not None:
                    self.mesure(etape, "res_%s_amortissement" % cle, arrondi(amort, 3), "", libelle=self.L("res_amort", axe=axe))
                reco = analyse_filtre(dest, float(self.config.get("printer", {}).get("square_corner_velocity", 5.0)))
                self.infos["filtres_" + cle] = reco
                if reco.get("recommande"):
                    nom, fq = reco["recommande"]
                    self.mesure(etape, "res_%s_filtre" % cle, "%s @ %.1f Hz" % (nom, fq), verdict="info",
                                libelle=self.L("res_filtre", axe=axe))
                    acc = reco.get("accel_max", {}).get(nom)
                    if acc:
                        self.mesure(etape, "res_%s_accel_max" % cle, acc, "mm/s2", libelle=self.L("res_accel", axe=axe))
                    vib = reco.get("vibrations", {}).get(nom)
                    if vib is not None:
                        self.mesure(etape, "res_%s_vibrations" % cle, vib, "%", libelle=self.L("res_vib", axe=axe))
        if "a" in courbes and "b" in courbes:
            corr = correlation(courbes["a"][1], courbes["b"][1])
            pa, _ = pic_amortissement(*courbes["a"])
            pb, _ = pic_amortissement(*courbes["b"])
            self.mesure(etape, "courroies_similitude", arrondi(corr * 100.0, 1), "%")
            self.mesure(etape, "courroies_ecart_pic", arrondi(abs(pa - pb), 1), "Hz")
        for cles, titre, nom in ((("x", "y"), self.L("graph_res_xy"), "resonances_xy.svg"),
                                 (("a", "b"), self.L("graph_courroies"), "courroies.svg")):
            if all(c in courbes for c in cles):
                f = os.path.join(self.dossier, nom)
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(svg_courbes([(c.upper(), courbes[c][0], courbes[c][1]) for c in cles], titre))
                self.images.append(f)
        if self.accel_actif:
            self.nettoyer_actif(redemarrer=True)

    def e_tmc(self, etape):
        if not self.tmcs:
            return "ignore"
        st = self.mr.etat({t: None for t in self.tmcs})
        defauts = ("ot", "otpw", "s2ga", "s2gb", "s2vsa", "s2vsb", "ola", "olb", "uv_cp", "drv_err", "reset")
        for t in sorted(self.tmcs):
            s = st.get(t, {}) or {}
            nom = t.split(" ", 1)[-1]
            ds = s.get("drv_status") or {}
            actifs = [k for k in defauts if ds.get(k)]
            self.mesure(etape, "tmc_defauts_" + nom, ", ".join(actifs) if actifs else self.L("rep_aucun"),
                        verdict="nok" if actifs else "ok", libelle=self.L("tmc_defauts", s=nom))
            if s.get("run_current") is not None:
                self.mesure(etape, "tmc_courant_" + nom, arrondi(s["run_current"], 3), "A", verdict="info",
                            libelle=self.L("tmc_courant", s=nom))
            if s.get("temperature") is not None:
                k = "tmc_temp_" + nom
                self.seuils.setdefault(k, self.seuils.get("tmc_temp"))
                self.mesure(etape, k, arrondi(s["temperature"], 1), "C", libelle=self.L("tmc_temp", s=nom))

    def e_chauffe(self, etape):
        cibles = {}
        for h in self.chauffes:
            cibles[h] = float(self.modele.get("temp_lit" if h == "heater_bed" else "temp_buse", 60 if h == "heater_bed" else 220))
        gen = [v for v in self.ventilos if v.startswith(("fan_generic ", "output_pin "))]
        capt = [c for c in self.capteurs_temp if c.startswith("temperature_sensor ")]
        avant = self.mr.etat({o: None for o in gen + capt}) if gen + capt else {}
        self.message("msg_chauffe")
        for h, c in cibles.items():
            if h == "heater_bed":
                self.g("SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=%.0f" % c)
            else:
                self.g("SET_HEATER_TEMPERATURE HEATER=%s TARGET=%.0f" % (h, c))
        t0 = time.time()
        atteint, maxi, serie = {}, {h: -999.0 for h in cibles}, {h: [] for h in cibles}
        delai_max = float(self.seuils.get("_chauffe_delai_max", 900) or 900)
        while len(atteint) < len(cibles) and time.time() - t0 < delai_max:
            self.dormir(1)
            st = self.mr.etat({h: ["temperature"] for h in cibles})
            for h in cibles:
                t = float(st[h]["temperature"])
                serie[h].append((round(time.time() - t0, 1), round(t, 2)))
                if h in atteint:
                    maxi[h] = max(maxi[h], t)
                elif t >= cibles[h] - 1.0:
                    atteint[h] = time.time() - t0
                    maxi[h] = t
            self.etat["message"] = self.L("msg_chauffe_suivi", texte=", ".join(
                "%s %.0f/%.0f" % (self.nom_h(h), serie[h][-1][1], cibles[h]) for h in cibles))
            self.publier()
        for h in cibles:
            k = "chauffe_temps_" + h
            self.seuils.setdefault(k, self.seuils.get("chauffe_temps_lit" if h == "heater_bed" else "chauffe_temps_buse"))
            self.mesure(etape, k, arrondi(atteint.get(h), 0) if h in atteint else None, "s",
                        libelle=self.L("chauffe_temps", h=self.nom_h(h)))
        # Stabilite
        duree = float(self.seuils.get("_stabilite_duree", 120) or 120)
        self.message("msg_stabilite", s=int(duree))
        ech = {h: [] for h in cibles}
        t1 = time.time()
        while time.time() - t1 < duree:
            self.dormir(1)
            st = self.mr.etat({h: ["temperature"] for h in cibles})
            for h in cibles:
                t = float(st[h]["temperature"])
                ech[h].append(t)
                maxi[h] = max(maxi[h], t)
                serie[h].append((round(time.time() - t0, 1), round(t, 2)))
        for h in cibles:
            if ech[h]:
                ecarts = [abs(x - cibles[h]) for x in ech[h]]
                k = "stab_ecart_" + h
                self.seuils.setdefault(k, self.seuils.get("stab_ecart"))
                self.mesure(etape, k, arrondi(max(ecarts), 2), "C", libelle=self.L("stab_ecart", h=self.nom_h(h)))
                k = "depassement_" + h
                self.seuils.setdefault(k, self.seuils.get("depassement"))
                self.mesure(etape, k, arrondi(max(0.0, maxi[h] - cibles[h]), 2), "C", libelle=self.L("depassement", h=self.nom_h(h)))
        # Capteurs : hausse pendant la chauffe (verifie l'affectation des sondes) ; ventilateurs pilotes
        apres = self.mr.etat({o: None for o in gen + capt}) if gen + capt else {}
        for c in capt:
            ta, tb = (avant.get(c) or {}).get("temperature"), (apres.get(c) or {}).get("temperature")
            if ta is not None and tb is not None:
                nom = c.split(" ", 1)[1]
                self.mesure(etape, "hausse_" + nom, arrondi(float(tb) - float(ta), 1), "C", verdict="info",
                            libelle=self.L("hausse_capteur", c=nom))
        for v in gen:
            sa, sb = vitesse(avant.get(v)), vitesse(apres.get(v))
            if sa is None or sb is None:
                continue
            nom = v.split(" ", 1)[1]
            auto = nom in self.modele.get("ventilos_auto", [])
            self.mesure(etape, "ventilo_auto_" + nom, "%d %% > %d %%" % (round(float(sa) * 100), round(float(sb) * 100)),
                        verdict=("ok" if float(sb) > float(sa) else "attention") if auto else "info",
                        libelle=self.L("ventilo_auto", v=nom))
        self.infos["chauffe"] = {"cibles": cibles, "courbes": serie}
        f = os.path.join(self.dossier, "chauffe.svg")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(svg_temps(serie, cibles, self.L("graph_chauffe")))
        self.images.append(f)
        # Ventilateurs a tachymetre, chauffe en cours
        st = self.mr.etat({v: ["rpm", "speed", "value"] for v in self.ventilos})
        for v in self.ventilos:
            rpm = (st.get(v) or {}).get("rpm")
            if rpm is not None:
                nom = v.split(" ", 1)[-1]
                k = "ventilo_rpm_" + nom
                self.seuils.setdefault(k, self.seuils.get("ventilo_rpm"))
                self.mesure(etape, k, int(rpm), "tr/min", libelle=self.L("ventilo_rpm", v=nom))
        # PID (production)
        if self.args.mode == "production":
            for h, c in cibles.items():
                self.message("msg_pid", h=self.nom_h(h))
                lignes = self.g("PID_CALIBRATE HEATER=%s TARGET=%.0f" % (h, c), delai=1800)
                m = re.search(r"pid_Kp=([\d.]+) pid_Ki=([\d.]+) pid_Kd=([\d.]+)", "\n".join(lignes))
                if m:
                    self.mesure(etape, "pid_" + h, "Kp %s Ki %s Kd %s" % m.groups(), verdict="info", libelle=self.L("pid", h=self.nom_h(h)))
                    self.infos.setdefault("pid", {})[h] = [float(x) for x in m.groups()]
        for h in cibles:
            if h != "heater_bed":
                continue
            self.g("SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0")

    def e_ventilateurs(self, etape):
        gen = [v for v in self.ventilos if v.startswith(("fan_generic ", "output_pin "))]
        avant = self.mr.etat({v: ["speed", "value"] for v in gen})
        self.g("M106 S255")
        for v in gen:
            self.g("SET_FAN_SPEED FAN=%s SPEED=1" % v.split(" ", 1)[1])
        self.dormir(5)
        st = self.mr.etat({v: ["rpm", "speed", "value"] for v in self.ventilos})
        a_voir = []
        for v in self.ventilos:
            rpm = (st.get(v) or {}).get("rpm")
            nom = v.split(" ", 1)[-1]
            if rpm is None:
                a_voir.append(nom)
                continue
            k = "ventilo_rpm_max_" + nom
            self.seuils.setdefault(k, self.seuils.get("ventilo_rpm"))
            self.mesure(etape, k, int(rpm), "tr/min", verdict="nok" if int(rpm) <= 0 else None,
                        libelle=self.L("ventilo_rpm_max", v=nom))
        # Ventilateurs sans tachymetre (piece, capot, alimentation...) : controle visuel, capot branche
        if a_voir:
            self.manuel(etape, "ventilo_visuel", self.question("q_ventilos", liste=", ".join(a_voir)))
        self.g("M107")
        for v in gen:
            sp = vitesse(avant.get(v)) or 0
            self.g("SET_FAN_SPEED FAN=%s SPEED=%.2f" % (v.split(" ", 1)[1], float(sp)))

    def e_extrusion(self, etape):
        lim = self.axe_limites()
        if lim.get("homed_axes", "") != "xyz":
            self.origine()
        zh = min(50.0, float(lim["axis_maximum"][2]) - 5)
        self.g("G90\nG1 Z%.1f F900" % zh)
        capteurs = self.mr.etat({c: None for c in self.capteurs_fil}) if self.capteurs_fil else {}
        for i, ext in enumerate(self.extrudeuses if self.args.mode != "production" else []):
            rep = self.question("q_filament", choix=("ok", "ignorer"), tete=i + 1)
            if rep != "ok":
                continue
            if self.double:
                self.g("T%d" % i, delai=300)
            temp = float(self.modele.get("temp_buse", 220))
            self.message("msg_chauffe_tete", tete=i + 1)
            self.g("M109 T%d S%.0f" % (i, temp) if self.double else "M109 S%.0f" % temp, delai=900)
            self.g("M83\nG1 E%.0f F180\nM400" % float(self.seuils.get("_extrusion_mm", 30) or 30), delai=600)
            self.manuel(etape, "extrusion_t%d" % i, self.question("q_extrusion", tete=i + 1))
        # Capteurs de filament : bascule
        for c in self.capteurs_fil:
            if not c.startswith("filament_switch_sensor"):
                continue
            nom = c.split(" ", 1)[1]
            def etat_cap():
                return self.mr.etat({c: ["filament_detected", "enabled"]})[c]
            e0 = etat_cap()
            if not e0.get("enabled", True):
                self.mesure(etape, "fil_" + nom, self.L("rep_desactive"), verdict="attention", libelle=self.L("fil_capteur", c=nom))
                continue
            r1 = self.question("q_fil_retirer", choix=("ignorer",), c=nom,
                               attente=lambda: "ok" if not etat_cap().get("filament_detected") else None, delai=180)
            if r1 != "ok":
                self.mesure(etape, "fil_" + nom, self.L("rep_" + ("ignore" if r1 == "ignorer" else "nok")),
                            verdict="ignore" if r1 == "ignorer" else "nok", libelle=self.L("fil_capteur", c=nom))
                continue
            r2 = self.question("q_fil_remettre", choix=("ignorer",), c=nom,
                               attente=lambda: "ok" if etat_cap().get("filament_detected") else None, delai=180)
            self.mesure(etape, "fil_" + nom, self.L("rep_ok" if r2 == "ok" else "rep_nok"),
                        verdict="ok" if r2 == "ok" else "nok", libelle=self.L("fil_capteur", c=nom))
        self.g("TURN_OFF_HEATERS")

    # -- etapes reprises du production board ----------------------------------
    def e_porte(self, etape):
        noms = self.modele.get("boutons_porte", ["door_button"])
        boutons = [b for b in self.objets if b.startswith("gcode_button ") and b.split(" ", 1)[1] in noms]
        if not boutons:
            return "ignore"
        # La detection de porte est desactivee d'origine (DOOR_DETECT dooractive = 0, au client de
        # l'activer) : activee pour le test seulement, valeur d'origine remise ensuite (meme en cas d'arret)
        macro = "gcode_macro DOOR_DETECT"
        origine = None
        if macro in self.objets:
            origine = (self.mr.etat({macro: ["dooractive"]}).get(macro) or {}).get("dooractive")
            self.g("SET_GCODE_VARIABLE MACRO=DOOR_DETECT VARIABLE=dooractive VALUE=1")
        try:
            self._test_portes(etape, boutons)
        finally:
            if origine is not None:
                try:
                    self.mr.gcode("SET_GCODE_VARIABLE MACRO=DOOR_DETECT VARIABLE=dooractive VALUE=%s" % int(origine or 0), delai=30)
                except Exception:
                    pass

    def _test_portes(self, etape, boutons):
        for b in boutons:
            def etat_b():
                try:
                    return (self.mr.etat({b: ["state"]}).get(b) or {}).get("state")
                except EtapeErreur:
                    return None
            e0 = etat_b()
            r1 = self.question("q_porte_1", choix=("ignorer",), attente=lambda: "ok" if etat_b() not in (e0, None) else None,
                               delai=120)
            if r1 == "ok":
                r1 = self.question("q_porte_2", choix=("ignorer",), attente=lambda: "ok" if etat_b() == e0 else None,
                                   delai=120)
            v = {"ok": "ok", "ignorer": "ignore"}.get(r1, "nok")
            self.mesure(etape, "porte_" + b.split(" ", 1)[1], self.L("rep_" + v), verdict=v, libelle=self.L("porte_detection"))
        self.manuel(etape, "porte_loquet", self.question("q_loquet", choix=("ok", "nok", "ignorer")))

    def e_arret_urgence(self, etape):
        if "gcode_button stop_button" not in self.objets:
            return "ignore"
        self.manuel(etape, "bouton_allume", self.question("q_bouton_allume", choix=("ok", "nok", "ignorer")))

        def coupe():
            try:
                return "ok" if self.mr.info().get("state") == "shutdown" else None
            except Exception:
                return None
        rep = self.question("q_stop", choix=("ignorer",), attente=coupe, delai=120)
        if rep == "ignorer":
            return "ignore"
        self.mesure(etape, "stop_bouton", self.L("rep_ok" if rep == "ok" else "rep_nok"), verdict="ok" if rep == "ok" else "nok")
        if rep != "ok":
            return
        self.message("msg_redemarrage_klipper")
        self.dormir(3)
        try:
            self.mr.post("/printer/firmware_restart", delai=30)
        except EtapeErreur:
            pass
        self.dormir(5)
        ok = self.mr.attendre_pret(180)
        self.mesure(etape, "stop_redemarrage", self.L("rep_ok" if ok else "rep_nok"), verdict="ok" if ok else "nok")
        if not ok:
            raise EtapeErreur(self.L("err_redemarrage"))

    def e_visuel(self, etape):
        d = lire_json(os.path.join(ICI, "visuel.json"), {}) or {}
        liste = d.get(self.modele.get("visuel", self.modele["id"])) or d.get("defaut", [])
        for i, it in enumerate(liste):
            rep = self.question("q_visuel", choix=("ok", "nok", "ignorer"), n=i + 1, total=len(liste), texte=it.get("texte", ""))
            v = {"ok": "ok", "nok": "nok", "ignorer": "ignore"}.get(rep, "nok")
            self.mesure(etape, "visuel_" + it.get("cle", str(i)), self.L("rep_" + v), verdict=v,
                        libelle=it.get("titre", it.get("texte", "")))

    def telecharger_vqcp(self):
        """VQCP du modele publie dans l'ERP (Production > Controles qualite) : copie dans gcodes/VQCP/."""
        cfg = lire_json(os.path.join(ICI, "config.json"), {}) or {}
        url = (cfg.get("url_vqcp") or "").strip()
        code = self.modele.get("erp") or ""
        if not url or not code:
            return None
        url = url.replace("{modele}", urllib.parse.quote(code))
        dossier = os.path.join(CONFIG.replace("config", "gcodes"), "VQCP")
        nom = "VQCP_%s.gcode" % re.sub(r"[^A-Za-z0-9_-]", "_", code)
        try:
            os.makedirs(dossier, exist_ok=True)
            with urllib.request.urlopen(url, timeout=60) as r:
                data = r.read()
            if len(data) < 100:
                return None
            with open(os.path.join(dossier, nom + ".tmp"), "wb") as fh:
                fh.write(data)
            os.replace(os.path.join(dossier, nom + ".tmp"), os.path.join(dossier, nom))
            return "VQCP/" + nom
        except Exception as e:
            self.infos["vqcp_telechargement"] = "%s : %s" % (url, e)
            return None

    def e_vqcp(self, etape):
        f = self.telecharger_vqcp()
        if f:
            self.mesure(etape, "vqcp_fichier", f, verdict="info", libelle=self.L("vqcp_erp"))
        else:
            try:
                fichiers = self.mr.get("/server/files/list?root=gcodes") or []
            except EtapeErreur:
                fichiers = []
            cand = [x for x in fichiers if "vqcp" in x.get("path", "").lower()]
            if not cand:
                self.mesure(etape, "vqcp_fichier", self.L("rep_absent"), verdict="attention")
                return
            f = max(cand, key=lambda x: x.get("modified", 0))["path"]
            self.mesure(etape, "vqcp_fichier", f, verdict="attention", libelle=self.L("vqcp_local"))
        if self.question("q_vqcp", choix=("lancer", "ignorer"), f=f) != "lancer":
            return "ignore"
        t0 = time.time()
        self.mr.post("/printer/print/start?filename=" + urllib.parse.quote(f))
        etat_fin = "standby"
        try:
            self.dormir(10)
            while True:
                st = self.mr.etat({"print_stats": ["state"], "display_status": ["progress"]})
                etat_fin = (st.get("print_stats") or {}).get("state")
                if etat_fin not in ("printing", "paused"):
                    break
                p = (st.get("display_status") or {}).get("progress") or 0
                self.etat["message"] = self.L("msg_vqcp", p=int(100 * float(p)))
                self.publier()
                self.dormir(5)
        except Arret:
            try:
                self.mr.post("/printer/print/cancel")
            except Exception:
                pass
            raise
        self.mesure(etape, "vqcp_duree", arrondi((time.time() - t0) / 60.0, 0), "min", verdict="info")
        if etat_fin != "complete":
            self.mesure(etape, "vqcp_impression", etat_fin, verdict="nok")
            return
        # Photo de la piece par chaque camera, ajoutee au rapport
        for i, img in enumerate(self.photos()):
            if img:
                nom = os.path.join(self.dossier, "vqcp_%d.jpg" % i)
                with open(nom, "wb") as fh:
                    fh.write(img)
                self.images.append(nom)
        self.manuel(etape, "vqcp_qualite", self.question("q_vqcp_qualite"))

    def e_remise_zero(self, etape):
        # Consigne de fin, puis remise a zero automatique (machine livree avec historique et statistiques a zero)
        self.manuel(etape, "purge", self.question("q_purge", choix=("ok", "nok", "ignorer")))
        try:
            self.mr.requete("DELETE", "/server/history/job?all=true")
        except EtapeErreur:
            pass
        self.mr.post("/server/history/reset_totals")
        tot = (self.mr.get("/server/history/totals") or {}).get("job_totals", {}) or {}
        reste = [k for k in ("total_jobs", "total_time", "total_print_time", "total_filament_used")
                 if float(tot.get(k) or 0) != 0]
        self.mesure(etape, "stats_zero", self.L("rep_ok") if not reste else ", ".join(reste),
                    verdict="ok" if not reste else "nok")

    # =========================================================================
    # Rapport
    # =========================================================================
    def ecrire_rapport(self):
        rapport = {"etat": self.etat, "infos": self.infos, "seuils": getattr(self, "seuils", {})}
        ecrire_json(os.path.join(self.dossier, "rapport.json"), rapport)
        with open(os.path.join(self.dossier, "rapport.html"), "w", encoding="utf-8") as fh:
            fh.write(self.html())

    def html(self):
        couleurs = {"ok": "#2e9e2e", "attention": "#d98a00", "nok": "#d02020", "erreur": "#d02020",
                    "a_definir": "#808080", "info": "#404040", "ignore": "#a0a0a0", "attente": "#a0a0a0", "en_cours": "#a0a0a0"}
        e = self.etat
        h = []
        h.append("<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>%s</title>" % esc(
            self.L("rapport_titre") + " " + (e.get("serie") or "")))
        h.append("<style>body{font-family:Arial,sans-serif;margin:24px;color:#222}h1{border-bottom:3px solid #96FF00}"
                 "table{border-collapse:collapse;width:100%;margin:8px 0 18px}td,th{border:1px solid #ccc;padding:4px 8px;"
                 "text-align:left;font-size:13px}th{background:#f0f0f0}.v{font-weight:bold}.g{display:inline-block;"
                 "margin:6px;vertical-align:top}img{max-width:420px;border:1px solid #ccc}</style></head><body>")
        v = e.get("verdict") or ""
        h.append("<h1>%s</h1>" % esc(self.L("rapport_titre")))
        h.append("<table><tr><th>%s</th><td>%s</td><th>%s</th><td>%s</td></tr>" % (
            esc(self.L("id_serie")), esc(e.get("serie")), esc(self.L("id_modele")), esc(self.modele.get("erp", "") if hasattr(self, "modele") else "")))
        h.append("<tr><th>%s</th><td>%s</td><th>%s</th><td>%s</td></tr>" % (
            esc(self.L("rapport_date")), esc(e.get("debut")), esc(self.L("id_operateur")), esc(e.get("operateur"))))
        h.append("<tr><th>%s</th><td>%s</td><th>%s</th><td class='v' style='color:%s'>%s</td></tr></table>" % (
            esc(self.L("rapport_mode")), esc(self.L("mode_" + e.get("mode", ""))), esc(self.L("rapport_verdict")),
            {"conforme": "#2e9e2e", "a_verifier": "#d98a00", "seuils_a_definir": "#808080"}.get(v, "#d02020"),
            esc(self.L("verdict_" + v))))
        for et in e["etapes"]:
            h.append("<h2 style='color:%s'>%s - %s</h2>" % (couleurs.get(et["etat"], "#222"), esc(et["titre"]), esc(self.L("etat_" + et["etat"]))))
            if et.get("note"):
                h.append("<p>%s</p>" % esc(et["note"]))
            if et["mesures"]:
                h.append("<table><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr>" % (
                    esc(self.L("col_mesure")), esc(self.L("col_valeur")), esc(self.L("col_seuil")), esc(self.L("col_verdict"))))
                for m in et["mesures"]:
                    h.append("<tr><td>%s</td><td>%s %s</td><td>%s</td><td class='v' style='color:%s'>%s</td></tr>" % (
                        esc(m["libelle"]), esc(m["valeur"]), esc(m["unite"]), esc(m["seuil"]),
                        couleurs.get(m["verdict"], "#222"), esc(self.L("etat_" + m["verdict"]))))
                h.append("</table>")
        if self.images:
            h.append("<h2>%s</h2>" % esc(self.L("rapport_graphiques")))
            for f in self.images:
                nom = os.path.basename(f)
                if nom.endswith(".svg"):
                    h.append("<div class='g'>%s</div>" % (lire(f, "") or ""))
                elif nom.endswith(".jpg"):
                    b = base64.b64encode(open(f, "rb").read()).decode()
                    h.append("<div class='g'><img src='data:image/jpeg;base64,%s' alt='%s'></div>" % (b, esc(nom)))
        h.append("<p style='color:#888;font-size:11px'>VyperOS %s %s - %s min</p></body></html>" % (
            esc(self.L("rapport_titre")), VERSION, e.get("duree_min", "")))
        return "\n".join(h)


# -----------------------------------------------------------------------------
# Analyse
# -----------------------------------------------------------------------------
def esc(x):
    s = "" if x is None else str(x)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&#39;")


def lire_psd(fichier):
    freq, psd = [], []
    with open(fichier) as fh:
        entete = fh.readline().strip().split(",")
        i_f = entete.index("freq")
        i_p = entete.index("psd_xyz") if "psd_xyz" in entete else len(entete) - 1
        for l in fh:
            p = l.strip().split(",")
            if len(p) <= max(i_f, i_p):
                continue
            try:
                freq.append(float(p[i_f]))
                psd.append(float(p[i_p]))
            except ValueError:
                pass
    return freq, psd


def pic_amortissement(freq, psd, fmin=10.0, fmax=150.0):
    idx = [i for i, f in enumerate(freq) if fmin <= f <= fmax]
    if not idx:
        return 0.0, None
    ip = max(idx, key=lambda i: psd[i])
    pmax = psd[ip]
    moitie = pmax / 2.0
    g = ip
    while g > 0 and psd[g] > moitie:
        g -= 1
    d = ip
    while d < len(psd) - 1 and psd[d] > moitie:
        d += 1
    f0 = freq[ip]
    if g == ip or d == ip or f0 <= 0:
        return f0, None
    return f0, (freq[d] - freq[g]) / (2.0 * f0)


def correlation(a, b):
    n = min(len(a), len(b))
    if n < 3:
        return 0.0
    a, b = a[:n], b[:n]
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(sum((x - ma) ** 2 for x in a))
    db = math.sqrt(sum((y - mb) ** 2 for y in b))
    return num / (da * db) if da and db else 0.0


def analyse_filtre(fichier_csv, scv=5.0):
    """Filtre recommande par le module officiel de Klipper (analyse_shaper.py, sans matplotlib)."""
    py = KLIPPY_PY if os.path.exists(KLIPPY_PY) else sys.executable
    env = dict(os.environ, VYPER_KLIPPER=KLIPPER)
    try:
        p = subprocess.run([py, os.path.join(ICI, "analyse_shaper.py"), fichier_csv, str(scv)], capture_output=True,
                           text=True, timeout=600, env=env)
        res = json.loads(p.stdout.strip().splitlines()[-1])
        if res.get("recommande"):
            res["recommande"] = tuple(res["recommande"])
        return res
    except Exception as e:
        return {"erreur": "%s %s" % (e, (p.stderr[-500:] if "p" in locals() else ""))}


# -----------------------------------------------------------------------------
# Graphiques SVG (sans dependance)
# -----------------------------------------------------------------------------
PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e"]


def svg_cadre(titre, l=600, h=320):
    return ["<svg xmlns='http://www.w3.org/2000/svg' width='%d' height='%d' viewBox='0 0 %d %d' font-family='Arial' font-size='12'>" % (l, h, l, h),
            "<rect width='%d' height='%d' fill='white'/>" % (l, h),
            "<text x='%d' y='18' text-anchor='middle' font-size='14' font-weight='bold'>%s</text>" % (l // 2, esc(titre))]


def svg_courbes(series, titre, l=600, h=320):
    s = svg_cadre(titre, l, h)
    x0, y0, x1, y1 = 50, 30, l - 15, h - 35
    fmax = max(max(f) for _, f, _ in series if f) if series else 1
    pmax = max(max(p) for _, _, p in series if p) if series else 1
    pmax = pmax or 1
    s.append("<rect x='%d' y='%d' width='%d' height='%d' fill='none' stroke='#999'/>" % (x0, y0, x1 - x0, y1 - y0))
    for k in range(0, int(fmax) + 1, 25):
        x = x0 + (x1 - x0) * k / fmax
        s.append("<line x1='%.1f' y1='%d' x2='%.1f' y2='%d' stroke='#eee'/><text x='%.1f' y='%d' text-anchor='middle'>%d</text>" % (x, y0, x, y1, x, y1 + 14, k))
    s.append("<text x='%d' y='%d' text-anchor='middle'>Hz</text>" % ((x0 + x1) // 2, h - 4))
    for i, (nom, f, p) in enumerate(series):
        pts = " ".join("%.1f,%.1f" % (x0 + (x1 - x0) * a / fmax, y1 - (y1 - y0) * b / pmax) for a, b in zip(f, p))
        c = PALETTE[i % len(PALETTE)]
        s.append("<polyline fill='none' stroke='%s' stroke-width='1.5' points='%s'/>" % (c, pts))
        s.append("<text x='%d' y='%d' fill='%s' font-weight='bold'>%s</text>" % (x1 - 40, y0 + 16 + 14 * i, c, esc(nom)))
    s.append("</svg>")
    return "\n".join(s)


def svg_temps(series, cibles, titre, l=600, h=320):
    s = svg_cadre(titre, l, h)
    x0, y0, x1, y1 = 50, 30, l - 15, h - 35
    tmax = max((v[-1][0] for v in series.values() if v), default=1) or 1
    vmax = max([max((p[1] for p in v), default=0) for v in series.values()] + list(cibles.values()) + [50]) * 1.05
    s.append("<rect x='%d' y='%d' width='%d' height='%d' fill='none' stroke='#999'/>" % (x0, y0, x1 - x0, y1 - y0))
    for k in range(0, int(vmax) + 1, 50):
        y = y1 - (y1 - y0) * k / vmax
        s.append("<line x1='%d' y1='%.1f' x2='%d' y2='%.1f' stroke='#eee'/><text x='%d' y='%.1f' text-anchor='end'>%d</text>" % (x0, y, x1, y, x0 - 4, y + 4, k))
    s.append("<text x='%d' y='%d' text-anchor='middle'>s (0 - %d)</text>" % ((x0 + x1) // 2, h - 4, int(tmax)))
    for i, (nom, v) in enumerate(sorted(series.items())):
        c = PALETTE[i % len(PALETTE)]
        pts = " ".join("%.1f,%.1f" % (x0 + (x1 - x0) * a / tmax, y1 - (y1 - y0) * b / vmax) for a, b in v)
        s.append("<polyline fill='none' stroke='%s' stroke-width='1.5' points='%s'/>" % (c, pts))
        yc = y1 - (y1 - y0) * cibles.get(nom, 0) / vmax
        s.append("<line x1='%d' y1='%.1f' x2='%d' y2='%.1f' stroke='%s' stroke-dasharray='4 3'/>" % (x0, yc, x1, yc, c))
        s.append("<text x='%d' y='%d' fill='%s' font-weight='bold' text-anchor='end'>%s</text>" % (x1 - 8, y1 - 10 - 14 * i, c, esc(nom)))
    s.append("</svg>")
    return "\n".join(s)


def svg_maillage(mat, titre, l=600, h=360):
    s = svg_cadre(titre, l, h)
    ny = len(mat)
    nx = len(mat[0]) if ny else 0
    if not nx:
        s.append("</svg>")
        return "\n".join(s)
    vals = [v for r in mat for v in r]
    vmin, vmax = min(vals), max(vals)
    ec = (vmax - vmin) or 1e-6
    x0, y0, w, hh = 60, 30, l - 160, h - 60
    cw, ch = w / nx, hh / ny
    for j, r in enumerate(mat):
        for i, v in enumerate(r):
            t = (v - vmin) / ec
            rr, gg, bb = int(255 * t), int(90 + 80 * (1 - abs(2 * t - 1))), int(255 * (1 - t))
            x = x0 + i * cw
            y = y0 + hh - (j + 1) * ch
            s.append("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' fill='rgb(%d,%d,%d)' stroke='white'/>" % (x, y, cw, ch, rr, gg, bb))
            s.append("<text x='%.1f' y='%.1f' text-anchor='middle' font-size='10' fill='white'>%.3f</text>" % (x + cw / 2, y + ch / 2 + 4, v))
    s.append("<text x='%d' y='%d'>max %.3f mm</text><text x='%d' y='%d'>min %.3f mm</text><text x='%d' y='%d'>%.3f mm</text>" % (
        l - 95, y0 + 20, vmax, l - 95, y0 + 40, vmin, l - 95, y0 + 70, vmax - vmin))
    s.append("</svg>")
    return "\n".join(s)


def main():
    p = argparse.ArgumentParser(description="VyperOS - controle de fin de chaine")
    p.add_argument("--mode", choices=("production", "diagnostic"), default="diagnostic")
    p.add_argument("--serie", default="")
    p.add_argument("--operateur", default="")
    p.add_argument("--etapes", default="", help="liste d'etapes (id separes par des virgules)")
    args = p.parse_args()
    os.makedirs(RUN, exist_ok=True)
    pid = lire(F_PID)
    if pid and pid.isdigit() and os.path.exists("/proc/%s" % pid):
        print("Un controle est deja en cours (pid %s)" % pid)
        sys.exit(1)
    Controle(args).lancer()


if __name__ == "__main__":
    main()
