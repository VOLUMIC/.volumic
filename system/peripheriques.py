#!/usr/bin/env python3
# -*- coding: ascii -*-
# =============================================================================
# VyperOS - activer / desactiver les peripheriques qui bloquent Klipper quand ils
# sont en defaut (sondes de protection et ambiante, accelerometre, detection de porte)
#
# Utilise par la page Systeme de l'ecran (KlipperScreen) et par Mainsail (appareils
# Moonraker [power] de type http, via le service vyperos-peripheriques).
# Seul printer.cfg est modifie (fichier propre a la machine, jamais touche par les
# mises a jour) ; les fichiers du depot .volumic restent intacts.
#   - sondes : desactivee = limites min_temp/max_temp levees dans printer.cfg (bloc VyperOS
#     en fin de fichier) : la sonde existe toujours pour les macros, mais une valeur hors
#     limites (sonde debranchee ou en court-circuit) n'arrete plus Klipper
#   - accelerometre : ligne [include .volumic/accelerometer/...] commentee / decommentee
#   - porte : variable_dooractive de [gcode_macro DOOR_DETECT] dans printer.cfg (0 / 1),
#     appliquee aussitot sans redemarrage
# Commandes :
#   peripheriques.py etat             -> JSON {nom: {"etat": "on"|"off", "libelle": ...}}
#   peripheriques.py on|off <nom>     -> change l'etat (refuse pendant une impression)
#   peripheriques.py moonraker        -> regenere vyperos_peripheriques.conf (Mainsail)
#   peripheriques.py serve            -> service HTTP local (127.0.0.1:7136) pour Moonraker
# =============================================================================
import glob
import json
import os
import re
import sys
import time
import urllib.request

CFG_DIR = "/home/Volumic/printer_data/config"
PRINTER_CFG = os.path.join(CFG_DIR, "printer.cfg")
MOONRAKER_INC = os.path.join(CFG_DIR, "vyperos_peripheriques.conf")
MOONRAKER = "http://127.0.0.1:7125"
PORT = 7136
DEBUT = "# --- VyperOS : peripheriques desactives (page Systeme / Mainsail), ne pas modifier ---"
FIN = "# --- fin VyperOS peripheriques ---"
KELVIN = -273.15
MAX_T = 99999999.9

# nom -> (libelle, noms de section possibles)
SONDES = [
    ("protection", "Sonde protection", ["Protection", "Protection_1"]),
    ("protection1", "Sonde protection T1", ["Protection1", "Protection_2"]),
    ("chambre", "Sonde ambiante", ["Chambre"]),
]
RE_ACC = re.compile(r'^(\s*)(#\s*)?(\[include\s+\.volumic/accelerometer/[^\]]+\])(.*)$')
RE_INC = re.compile(r'^\s*\[include\s+([^\]]+)\]')


def lire(chemin):
    with open(chemin, encoding="utf-8", errors="replace", newline="") as f:
        return f.read()


def ecrire_printer_cfg(texte):
    ancien = lire(PRINTER_CFG)
    if ancien == texte:
        return False
    with open(PRINTER_CFG + ".vyperos_avant", "w", encoding="utf-8", newline="") as f:
        f.write(ancien)
    tmp = PRINTER_CFG + ".vyperos_tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(texte)
    os.replace(tmp, PRINTER_CFG)
    return True


def sections_incluses():
    """Sections definies par printer.cfg et ses fichiers inclus (includes actifs)."""
    vus, sections = set(), set()

    def parcourt(chemin):
        chemin = os.path.realpath(chemin)
        if chemin in vus or not os.path.isfile(chemin):
            return
        vus.add(chemin)
        for ligne in lire(chemin).splitlines():
            m = RE_INC.match(ligne)
            if m:
                motif = os.path.join(os.path.dirname(chemin), m.group(1).strip())
                for f in sorted(glob.glob(motif)):
                    parcourt(f)
                continue
            m = re.match(r'^\[([^\]]+)\]', ligne)
            if m:
                sections.add(" ".join(m.group(1).split()))
    parcourt(PRINTER_CFG)
    return sections


def bloc_vyperos(texte):
    """Retourne (texte sans le bloc VyperOS, sondes desactivees dans le bloc)."""
    lignes = texte.splitlines(keepends=True)
    garde, coupees, dedans, apres = [], [], False, False
    for l in lignes:
        s = l.strip()
        if s == DEBUT:
            dedans = True
            continue
        if s == FIN:
            dedans, apres = False, True
            continue
        if apres:
            apres = False
            if s == "":
                continue   # ligne vide ajoutee avec le bloc

        if dedans:
            m = re.match(r'^\[temperature_sensor\s+([^\]]+)\]', s)
            if m:
                coupees.append(m.group(1).strip())
        else:
            garde.append(l)
    return "".join(garde), coupees


def avec_bloc(texte, coupees):
    sans, _ = bloc_vyperos(texte)
    if not coupees:
        return sans
    nl = "\r\n" if "\r\n" in sans else "\n"
    bloc = [DEBUT]
    for nom in coupees:
        bloc += ["[temperature_sensor %s]" % nom, "min_temp: %s" % KELVIN, "max_temp: %s" % MAX_T]
    bloc.append(FIN)
    bloc = nl.join(bloc) + nl
    # Avant le bloc SAVE_CONFIG de Klipper (#*#), sinon en fin de fichier
    i = sans.find("#*# <---")
    if i < 0:
        return sans + ("" if sans.endswith("\n") else nl) + bloc + nl
    return sans[:i] + bloc + nl + sans[i:]


def porte_valeur(texte):
    m = re.search(r'^\[gcode_macro\s+DOOR_DETECT\]\s*\r?\n(?:[^\[]*?\n)??\s*variable_dooractive\s*:\s*(\d)',
                  texte, re.M)
    return int(m.group(1)) if m else 0


PUCES_ACC = ("adxl345", "lis2dw", "lis3dh", "mpu9250", "icm20948", "bmi160")


def accelerometre_detecte(include):
    """VOLUMIC (20/11/2026) : accelerometre USB physiquement branche (port serie de [mcu Accelerometre])."""
    try:
        chemin = os.path.join(CFG_DIR, include.split(None, 1)[1].rstrip("]").strip())
        for ligne in lire(chemin).splitlines():
            ligne = ligne.split("#", 1)[0].strip()
            if ligne.startswith("serial:"):
                return os.path.exists(ligne.split(":", 1)[1].strip())
    except (OSError, IndexError):
        pass
    return True  # pas de port serie connu : on ne peut pas savoir, le bouton reste actif


def etat():
    texte = lire(PRINTER_CFG)
    sections = sections_incluses()
    _, coupees = bloc_vyperos(texte)
    res = {}
    for nom, libelle, noms in SONDES:
        for sec in noms:
            if "temperature_sensor " + sec in sections:
                res[nom] = {"libelle": libelle, "section": sec,
                            "etat": "off" if sec in coupees else "on"}
                break
    acc = [RE_ACC.match(l) for l in texte.splitlines()]
    acc = [m for m in acc if m]
    if acc:
        res["accelerometre"] = {"libelle": "Accelerometre", "etat": "off" if acc[0].group(2) else "on",
                                "detecte": accelerometre_detecte(acc[0].group(3))}
    elif any(s.split()[0] in PUCES_ACC for s in sections):
        # VOLUMIC (20/11/2026) : accelerometre integre a la machine (ex. SV08 : [adxl345] sur la carte de tete) :
        # present et toujours actif, ne se desactive pas
        res["accelerometre"] = {"libelle": "Accelerometre", "etat": "on", "detecte": True, "integre": True}
    if "gcode_button door_button" in sections:
        res["porte"] = {"libelle": "Detection porte", "etat": "on" if porte_valeur(texte) == 1 else "off"}
    return res


def moonraker(chemin, data=None, timeout=10):
    req = urllib.request.Request(MOONRAKER + chemin, data=data, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}").get("result")


def impression_en_cours():
    try:
        st = moonraker("/printer/objects/query?print_stats")["status"]["print_stats"]["state"]
        return st in ("printing", "paused")
    except Exception:
        return False


def relancer_klipper():
    """FIRMWARE_RESTART si Klipper repond (meme en erreur), sinon redemarrage du service."""
    try:
        moonraker("/printer/firmware_restart", data=b"", timeout=15)
        return
    except Exception:
        pass
    try:
        moonraker("/machine/services/restart?service=klipper", data=b"", timeout=15)
    except Exception:
        pass


def changer(nom, voulu):
    if voulu not in ("on", "off"):
        raise ValueError("etat inconnu : %s" % voulu)
    perif = etat()
    if nom not in perif:
        raise ValueError("peripherique absent sur cette machine : %s" % nom)
    if perif[nom].get("integre"):
        raise ValueError("accelerometre integre a la machine : toujours actif")
    if perif[nom]["etat"] == voulu:
        return perif[nom]["etat"]
    if impression_en_cours():
        raise RuntimeError("impression en cours : changement refuse")
    texte = lire(PRINTER_CFG)
    if nom == "accelerometre":
        lignes = texte.splitlines(keepends=True)
        for i, l in enumerate(lignes):
            m = RE_ACC.match(l.rstrip("\r\n"))
            if m:
                fin = l[len(l.rstrip("\r\n")):]
                lignes[i] = m.group(1) + ("" if voulu == "on" else "#") + m.group(3) + m.group(4) + fin
        ecrire_printer_cfg("".join(lignes))
        relancer_klipper()
    elif nom == "porte":
        v = "1" if voulu == "on" else "0"
        if re.search(r'^\[gcode_macro\s+DOOR_DETECT\]', texte, re.M):
            texte = re.sub(r'(^\[gcode_macro\s+DOOR_DETECT\]\s*\r?\n(?:[^\[]*?\n)??\s*variable_dooractive\s*:\s*)\d',
                           lambda m: m.group(1) + v, texte, count=1, flags=re.M)
        else:
            nl = "\r\n" if "\r\n" in texte else "\n"
            ajout = "[gcode_macro DOOR_DETECT]" + nl + "variable_dooractive: " + v + nl + nl
            i = texte.find("# Vos param")
            if i < 0:
                i = texte.find("#*# <---")
            texte = texte + nl + ajout if i < 0 else texte[:i] + ajout + texte[i:]
        ecrire_printer_cfg(texte)
        try:   # effet immediat, sans redemarrage
            moonraker("/printer/gcode/script?script=SET_GCODE_VARIABLE%20MACRO%3DDOOR_DETECT%20VARIABLE%3Ddooractive%20VALUE%3D" + v,
                      data=b"")
        except Exception:
            pass
    else:
        sec = perif[nom]["section"]
        _, coupees = bloc_vyperos(texte)
        coupees = [c for c in coupees if c != sec]
        if voulu == "off":
            coupees.append(sec)
        ecrire_printer_cfg(avec_bloc(texte, coupees))
        relancer_klipper()
    return voulu


def conf_moonraker():
    """Appareils [power] Moonraker (interrupteurs Mainsail) des peripheriques presents."""
    lignes = ["# VyperOS : genere automatiquement par peripheriques.py, ne pas modifier",
              "# Interrupteurs Mainsail des peripheriques (menu alimentation en haut a droite)", ""]
    noms = {"protection": "Sonde_protection", "protection1": "Sonde_protection_T1",
            "chambre": "Sonde_ambiante", "accelerometre": "Accelerometre", "porte": "Detection_porte"}
    for nom in etat():
        base = "http://127.0.0.1:%d/p/%s/" % (PORT, nom)
        lignes += ["[power %s]" % noms[nom], "type: http",
                   "on_url: " + base + "on", "off_url: " + base + "off", "status_url: " + base + "etat",
                   'response_template: {% set r = http_request.last_response().json() %}{r["etat"]}',
                   "locked_while_printing: True", ""]
    texte = "\n".join(lignes)
    ancien = lire(MOONRAKER_INC) if os.path.exists(MOONRAKER_INC) else None
    if ancien == texte:
        return False
    with open(MOONRAKER_INC, "w", encoding="utf-8") as f:
        f.write(texte)
    return True


def serve():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            m = re.match(r'^/p/([a-z0-9]+)/(on|off|etat)$', self.path)
            code, rep = 200, {}
            try:
                if not m:
                    code, rep = 404, {"erreur": "inconnu"}
                elif m.group(2) == "etat":
                    rep = {"etat": etat()[m.group(1)]["etat"]}
                else:
                    rep = {"etat": changer(m.group(1), m.group(2))}
            except Exception as e:
                code, rep = 409, {"erreur": str(e)}
            corps = json.dumps(rep).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

    # Interrupteurs Mainsail a jour avec les peripheriques presents ; Moonraker relu si besoin
    try:
        if conf_moonraker():
            for _ in range(30):
                try:
                    moonraker("/machine/services/restart?service=moonraker", data=b"")
                    break
                except Exception:
                    time.sleep(2)
    except Exception as e:
        print("conf moonraker : %s" % e, flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()


if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        if a[:1] == ["etat"]:
            print(json.dumps(etat()))
        elif len(a) == 2 and a[0] in ("on", "off"):
            print(json.dumps({"etat": changer(a[1], a[0])}))
        elif a[:1] == ["moonraker"]:
            print("modifie" if conf_moonraker() else "inchange")
        elif a[:1] == ["serve"]:
            serve()
        else:
            print(__doc__ or "usage : etat | on|off <nom> | moonraker | serve")
            sys.exit(2)
    except Exception as e:
        print(json.dumps({"erreur": str(e)}))
        sys.exit(1)
