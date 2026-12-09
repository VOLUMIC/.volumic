#!/usr/bin/env python3
# =============================================================================
# VyperOS - ecran de demarrage (Plymouth) avec une ligne de texte en bas de l'ecran
#
# Theme « vyperos » : meme logo et meme animation que le theme Armbian de la machine
# (images recopiees), plus une ligne de texte en bas :
#   - demarrage : etape en cours, avec les noms de la page Mettre a jour (Pilotage machine,
#     Communication, Interface Web, Ecran...) et l'avancement en %
#   - arret / redemarrage : « Arret en cours... » / « Redemarrage... » ; a la fin de l'arret
#     (et par poweroff.sh), page « Vous pouvez maintenant eteindre electriquement votre
#     imprimante 3D » : icone Alimentation et texte en gros, centres (20/11/2026 ; texte reduit le 09/12/2026)
#   - messages de VyperOS (mise a jour du systeme, fin de mise a jour) par vyperos-splash
# Textes dans la langue de l'ecran (KlipperScreen.conf), noms des modules lus dans les
# traductions de l'ecran (identiques a la page Mettre a jour).
#
# python3 vyperos_splash.py install   (root) : installe / met a jour le theme si besoin.
#   Lance a chaque demarrage par system.sh : ne fait rien si rien n'a change (langue, logo,
#   animation, police, ce fichier) ; sinon reconstruit l'initramfs (une fois, ~1 min).
#   Le theme « volumic-inverse » (VS30 ULTRA passee en Performance, ecran retourne) est conserve.
# =============================================================================
import gettext
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
THEME = "vyperos"
DOSSIER_THEME = "/usr/share/plymouth/themes/" + THEME
SOURCE_IMAGES = "/usr/share/plymouth/themes/armbian"   # logo VOLUMIC installe par system_files.list
ANIMATION = os.path.join(ICI, "animation")             # animation du theme Armbian (copie, aussi pour la SV08)
LOGO_DEPOT = os.path.join(os.path.dirname(ICI), "watermark.png")
POLICE_SRC = os.path.join(ICI, "Montserrat-Medium.ttf")
ICONE_FIN = os.path.join(ICI, "alimentation.png")      # icone de la page « Vous pouvez maintenant eteindre... »
POLICE_DST = "/usr/share/fonts/truetype/vyperos/Montserrat-Medium.ttf"
HOOK = "/etc/initramfs-tools/hooks/vyperos-splash"
TEXTES = "/etc/vyperos/splash"
OUTIL = "/usr/local/bin/vyperos-splash"
FIN_ARRET = "/lib/systemd/system-shutdown/vyperos-splash"
SERVICE = "/etc/systemd/system/vyperos-splash-arret.service"
KS = "/home/Volumic/KlipperScreen"
KS_CONF = "/home/Volumic/printer_data/config/KlipperScreen.conf"
LANGUES = ("fr", "en", "de", "es", "it", "ru", "uk")

# Textes propres a l'ecran de demarrage
T = {
    "demarrage": {"fr": "Démarrage", "en": "Starting", "de": "Start", "es": "Inicio", "it": "Avvio",
                  "ru": "Запуск", "uk": "Запуск"},
    "arret": {"fr": "Arrêt en cours…", "en": "Shutting down…", "de": "Wird heruntergefahren…",
              "es": "Apagando…", "it": "Spegnimento in corso…", "ru": "Выключение…", "uk": "Вимкнення…"},
    "redemarrage": {"fr": "Redémarrage…", "en": "Restarting…", "de": "Neustart…", "es": "Reiniciando…",
                    "it": "Riavvio in corso…", "ru": "Перезагрузка…", "uk": "Перезавантаження…"},
    "eteindre": {"fr": "Vous pouvez maintenant éteindre électriquement votre imprimante 3D",
                 "en": "Your 3D printer can now be safely switched off",
                 "de": "Sie können Ihren 3D-Drucker jetzt vom Strom trennen",
                 "es": "Ya puede desconectar la alimentación de su impresora 3D",
                 "it": "Ora potete spegnere elettricamente la vostra stampante 3D",
                 "ru": "Теперь можно отключить питание 3D-принтера",
                 "uk": "Тепер можна вимкнути живлення 3D-принтера"},
    "maj_systeme": {"fr": "Mise à jour du système VyperOS – ne pas éteindre",
                    "en": "VyperOS system update – do not switch off",
                    "de": "VyperOS-Systemaktualisierung – nicht ausschalten",
                    "es": "Actualización del sistema VyperOS – no apagar",
                    "it": "Aggiornamento del sistema VyperOS – non spegnere",
                    "ru": "Обновление системы VyperOS – не выключайте",
                    "uk": "Оновлення системи VyperOS – не вимикайте"},
    "maj_redemarrage": {"fr": "Mise à jour terminée – redémarrage…", "en": "Update complete – restarting…",
                        "de": "Aktualisierung abgeschlossen – Neustart…",
                        "es": "Actualización terminada – reiniciando…",
                        "it": "Aggiornamento completato – riavvio…",
                        "ru": "Обновление завершено – перезагрузка…",
                        "uk": "Оновлення завершено – перезавантаження…"},
    "maj_eteindre": {"fr": "Mise à jour terminée – éteignez la machine",
                     "en": "Update complete – switch off the machine",
                     "de": "Aktualisierung abgeschlossen – Maschine ausschalten",
                     "es": "Actualización terminada – apague la máquina",
                     "it": "Aggiornamento completato – spegnete la macchina",
                     "ru": "Обновление завершено – выключите машину",
                     "uk": "Оновлення завершено – вимкніть машину"},
    "paquets": {"fr": "paquets", "en": "packages", "de": "Pakete", "es": "paquetes", "it": "pacchetti",
                "ru": "пакеты", "uk": "пакети"},
    "logiciels": {"fr": "logiciels", "en": "software", "de": "Software", "es": "programas",
                  "it": "programmi", "ru": "программы", "uk": "програми"},
}

# Services suivis au demarrage -> nom affiche (memes noms que la page Mettre a jour de l'ecran)
UNITES = [
    ("NetworkManager.service", "KlipperScreen", "Network"),
    ("NetworkManager-wait-online.service", "KlipperScreen", "Network"),
    ("rc-local.service", "volumic", "VyperOS"),
    ("klipper.service", "volumic", "Machine control"),
    ("moonraker.service", "volumic", "Communication"),
    ("nginx.service", "volumic", "Web interface"),
    ("crowsnest.service", "KlipperScreen", "Camera"),
    ("KlipperScreen.service", "volumic", "Screen"),
]


def langue():
    lg = None
    try:
        for ligne in open(KS_CONF, encoding="utf-8", errors="replace"):
            m = re.match(r"\s*(?:#~#\s*)?language\s*[=:]\s*([A-Za-z_]+)", ligne)
            if m:
                lg = m.group(1)
    except OSError:
        pass
    if not lg:
        try:
            m = re.search(r"LANG=\"?([a-z]{2})", open("/etc/default/locale").read())
            lg = m.group(1) if m else None
        except OSError:
            pass
    lg = (lg or "fr")[:2].lower()
    return lg if lg in LANGUES else "en"


def traduire(domaine, texte, lg):
    try:
        t = gettext.translation(domaine, os.path.join(KS, "ks_includes", "locales"), languages=[lg])
        return t.gettext(texte)
    except Exception:
        return texte


def taille_ecran():
    try:
        w, h = open("/sys/class/graphics/fb0/virtual_size").read().strip().split(",")
        return int(w), int(h)
    except Exception:
        return 1024, 600


def chaine(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def minuscules(nom, lg):
    # « Demarrage reseau 37% » : nom du module en minuscules (sauf allemand et noms propres type VyperOS)
    if lg == "de":
        return nom
    return " ".join(m if any(c.isupper() for c in m[1:]) else m.lower() for m in nom.split(" "))


def deux_lignes(t):
    # coupe le texte en 2 lignes de longueurs proches, sur une espace
    mots = t.split(" ")
    if len(mots) < 2:
        return t, ""
    meilleur = None
    for i in range(1, len(mots)):
        a, b = " ".join(mots[:i]), " ".join(mots[i:])
        ecart = abs(len(a) - len(b))
        if meilleur is None or ecart < meilleur[0]:
            meilleur = (ecart, a, b)
    return meilleur[1], meilleur[2]


def script_theme(lg, images):
    w, h = taille_ecran()
    taille = max(12, round(h * 24 / 600))      # ~2 fois le texte de la console
    marge = max(10, round(h * 0.045))
    polices = ["Montserrat Medium %d" % t for t in (taille, round(taille * 0.85), round(taille * 0.72))]
    s = []
    a = s.append
    a("# VyperOS - genere par vyperos_splash.py (ne pas modifier a la main)")
    a("Window.SetBackgroundTopColor(0, 0, 0);")
    a("Window.SetBackgroundBottomColor(0, 0, 0);")
    a("W = Window.GetWidth();")
    a("H = Window.GetHeight();")
    a("X0 = Window.GetX();")
    a("Y0 = Window.GetY();")
    a('logo.image = Image("watermark.png");')
    a("logo.sprite = Sprite(logo.image);")
    a("logo.sprite.SetX(X0 + W / 2 - logo.image.GetWidth() / 2);")
    a("logo.sprite.SetY(Y0 + H / 2 - logo.image.GetHeight() / 2);")   # meme place que le theme Armbian
    for i, nom in enumerate(images):
        a('anim[%d] = Image("%s");' % (i, nom))
    a("NB = %d;" % len(images))
    a("anim.sprite = Sprite(anim[0]);")
    a("anim.sprite.SetX(X0 + W / 2 - anim[0].GetWidth() / 2);")
    a("anim.sprite.SetY(Y0 + H * 0.7 - anim[0].GetHeight() / 2);")
    a("tic = 0;")
    a("loader = 1;")
    a("fin = 0;")
    grande = max(14, round(h * 30 / 600))     # texte de la page d'arret (reduit le 09/12/2026, etait 38)
    pol_fin = ["Montserrat Medium %d" % t for t in (grande, round(grande * 0.85), round(grande * 0.72))]
    l1, l2 = deux_lignes(T["eteindre"][lg])
    a("fun texte_fin(t) {")
    a('  img = Image.Text(t, 1, 1, 1, 1, "%s");' % pol_fin[0])
    for pol in pol_fin[1:]:
        a('  if (img.GetWidth() > global.W - %d) img = Image.Text(t, 1, 1, 1, 1, "%s");' % (2 * marge, pol))
    a("  return img;")
    a("}")
    a('icone.image = Image("alimentation.png");')
    a("icone.h = Math.Int(H * 0.30);")
    a("icone.image = icone.image.Scale(Math.Int(icone.image.GetWidth() * icone.h / icone.image.GetHeight()), icone.h);")
    a("icone.sprite = Sprite(icone.image);")
    a('ligne1.image = texte_fin("%s");' % chaine(l1))
    a('ligne2.image = texte_fin("%s");' % chaine(l2))
    a("ecart = Math.Int(H * 0.06);")
    a("bloc = icone.h + ecart + ligne1.image.GetHeight() + ligne2.image.GetHeight();")
    a("haut = Y0 + H / 2 - bloc / 2;")
    a("icone.sprite.SetX(X0 + W / 2 - icone.image.GetWidth() / 2);")
    a("icone.sprite.SetY(haut);")
    a("ligne1.sprite = Sprite(ligne1.image);")
    a("ligne1.sprite.SetX(X0 + W / 2 - ligne1.image.GetWidth() / 2);")
    a("ligne1.sprite.SetY(haut + icone.h + ecart);")
    a("ligne2.sprite = Sprite(ligne2.image);")
    a("ligne2.sprite.SetX(X0 + W / 2 - ligne2.image.GetWidth() / 2);")
    a("ligne2.sprite.SetY(haut + icone.h + ecart + ligne1.image.GetHeight());")
    a("icone.sprite.SetOpacity(0);")
    a("ligne1.sprite.SetOpacity(0);")
    a("ligne2.sprite.SetOpacity(0);")
    a("fun rafraichir() {")
    a("  if (global.loader == 1 && global.NB > 0) {")
    a("    global.tic++;")
    a("    global.anim.sprite.SetImage(global.anim[Math.Int(global.tic * global.NB / 100) % global.NB]);")  # un tour en 2 s, comme Armbian
    a("  }")
    a("}")
    a("Plymouth.SetRefreshFunction(rafraichir);")
    a("texte.sprite = Sprite();")
    a("texte.sprite.SetZ(10);")
    a("message = \"\";")
    a("etape = \"\";")
    a("pourcent = \"\";")
    a("p_affiche = -1;")
    a("fun afficher(t) {")
    a('  img = Image.Text(t, 1, 1, 1, 1, "%s");' % polices[0])
    for pol in polices[1:]:   # texte trop long pour la largeur de l'ecran : police plus petite
        a('  if (img.GetWidth() > global.W - %d) img = Image.Text(t, 1, 1, 1, 1, "%s");' % (2 * marge, pol))
    a("  global.texte.sprite.SetImage(img);")
    a("  global.texte.sprite.SetX(global.X0 + global.W / 2 - img.GetWidth() / 2);")
    a("  global.texte.sprite.SetY(global.Y0 + global.H - img.GetHeight() - %d);" % marge)
    a("}")
    a("fun ligne() {")
    a("  if (global.fin == 1) return;")
    a("  if (global.message != \"\") afficher(global.message);")
    a("  else afficher(global.etape + global.pourcent);")
    a("}")
    a("mode = Plymouth.GetMode();")
    a('if (mode == "shutdown") etape = "%s";' % chaine(T["arret"][lg]))
    a('else if (mode == "reboot") etape = "%s";' % chaine(T["redemarrage"][lg]))
    a('else etape = "%s";' % chaine(T["demarrage"][lg]))
    a("ligne();")
    a("fun statut(s) {")
    a('  if (s == "vyperos-sans-loader") { global.loader = 0; global.anim.sprite.SetOpacity(0); return; }')
    a('  if (s == "vyperos-avec-loader") { global.loader = 1; global.anim.sprite.SetOpacity(1); return; }')
    a('  if (s == "vyperos-fin") {')   # page « Vous pouvez maintenant eteindre... » : icone + gros texte
    a("    global.fin = 1; global.loader = 0;")
    a("    global.anim.sprite.SetOpacity(0); global.logo.sprite.SetOpacity(0); global.texte.sprite.SetOpacity(0);")
    a("    global.icone.sprite.SetOpacity(1); global.ligne1.sprite.SetOpacity(1); global.ligne2.sprite.SetOpacity(1);")
    a("    return;")
    a("  }")
    a('  if (global.mode != "boot") return;')
    demarrage = chaine(T["demarrage"][lg])
    premier = True
    for unite, domaine, nom in UNITES:
        lib = chaine(minuscules(traduire(domaine, nom, lg), lg))
        a('  %sif (s == "%s") global.etape = "%s %s";' % ("" if premier else "else ", unite, demarrage, lib))
        premier = False
    a("  ligne();")
    a("}")
    a("Plymouth.SetUpdateStatusFunction(statut);")
    a("fun avancement(duree, progression) {")
    a('  if (global.mode != "boot") return;')
    a("  p = Math.Int(progression * 100);")
    a("  if (p > 99) p = 99;")
    a("  if (p == global.p_affiche) return;")   # appelee a chaque image : texte redessine seulement si le % change
    a("  global.p_affiche = p;")
    a('  global.pourcent = " " + p + "%";')
    a("  ligne();")
    a("}")
    a("Plymouth.SetBootProgressFunction(avancement);")
    a("fun afficher_message(t) { global.message = t; ligne(); }")
    a("Plymouth.SetDisplayMessageFunction(afficher_message);")
    a('fun cacher_message(t) { global.message = ""; ligne(); }')
    a("Plymouth.SetHideMessageFunction(cacher_message);")
    return "\n".join(s) + "\n"


FICHIER_THEME = """[Plymouth Theme]
Name=VyperOS
Description=VyperOS : logo, animation et ligne de messages
ModuleName=script

[script]
ImageDir=%s
ScriptFile=%s/%s.script
""" % (DOSSIER_THEME, DOSSIER_THEME, THEME)

HOOK_TXT = """#!/bin/sh
# VyperOS : police de la ligne de messages de l'ecran de demarrage dans l'initramfs
PREREQ="plymouth"
prereqs() { echo "$PREREQ"; }
case "$1" in prereqs) prereqs; exit 0 ;; esac
[ -f %s ] || exit 0
mkdir -p "${DESTDIR}%s"
cp -a %s "${DESTDIR}%s/"
exit 0
""" % (POLICE_DST, os.path.dirname(POLICE_DST), POLICE_DST, os.path.dirname(POLICE_DST))

OUTIL_TXT = """#!/bin/sh
# VyperOS : messages sur l'ecran de demarrage (installe par vyperos_splash.py)
#   vyperos-splash message <texte> [detail] [pourcent]   (textes dans /etc/vyperos/splash)
#   vyperos-splash effacer | sans-loader | avec-loader
#   vyperos-splash ecran-fin <texte>   : affiche le logo (machine a eteindre), sans animation
#   vyperos-splash ecran-eteindre      : page « Vous pouvez maintenant eteindre... » (icone + gros texte)
#   vyperos-splash au-redemarrage <texte> : texte affiche au prochain arret / redemarrage
D=/etc/vyperos/splash
case "$1" in
	au-redemarrage) [ -f "$D/$2.txt" ] && echo "$2" > /run/vyperos_splash_arret; exit 0 ;;
	ecran-fin|ecran-eteindre)
		plymouth --ping 2>/dev/null || { plymouthd --mode=shutdown --attach-to-session && plymouth show-splash; } || exit 1
		sleep 1 ;;
esac
plymouth --ping 2>/dev/null || exit 1
case "$1" in
	message)
		t=$(cat "$D/$2.txt" 2>/dev/null) || exit 1
		if [ -n "$3" ]; then
			d=$(cat "$D/$3.txt" 2>/dev/null)
			t="$t ($d${4:+ $4 %})"
		fi
		plymouth display-message --text="$t" ;;
	ecran-fin)
		t=$(cat "$D/$2.txt" 2>/dev/null) || exit 1
		plymouth update --status=vyperos-sans-loader
		plymouth display-message --text="$t" ;;
	ecran-eteindre) plymouth update --status=vyperos-fin ;;
	effacer) plymouth hide-message --text="" 2>/dev/null; plymouth display-message --text="" ;;
	sans-loader) plymouth update --status=vyperos-sans-loader ;;
	avec-loader) plymouth update --status=vyperos-avec-loader ;;
	*) exit 1 ;;
esac
exit 0
"""

FIN_ARRET_TXT = """#!/bin/sh
# VyperOS : fin de l'arret (machine a l'arret) -> page « Vous pouvez maintenant eteindre... »
case "$1" in
	halt|poweroff)
		if plymouth --ping 2>/dev/null; then
			plymouth update --status=vyperos-fin
			sleep 3
		fi ;;
esac
exit 0
"""

SERVICE_TXT = """[Unit]
Description=VyperOS - message de fin de mise a jour sur l'ecran d'arret
DefaultDependencies=no
After=plymouth-reboot.service plymouth-poweroff.service plymouth-halt.service
ConditionPathExists=/run/vyperos_splash_arret

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'sleep 1; /usr/local/bin/vyperos-splash message "$(cat /run/vyperos_splash_arret)"'

[Install]
WantedBy=reboot.target poweroff.target halt.target
"""


def ecrire_si_change(chemin, contenu, mode=0o644):
    data = contenu.encode("utf-8") if isinstance(contenu, str) else contenu
    try:
        if open(chemin, "rb").read() == data:
            return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp-vyperos"
    with open(tmp, "wb") as f:
        f.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, chemin)
    return True


def theme_actuel():
    try:
        return subprocess.run(["plymouth-set-default-theme"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def installer():
    if os.geteuid() != 0:
        print("vyperos_splash : a lancer en root")
        return 1
    if not shutil.which("plymouth-set-default-theme"):
        print("vyperos_splash : Plymouth absent, rien a faire")
        return 0
    plugins = glob.glob("/usr/lib/*/plymouth/script.so") + glob.glob("/usr/lib/plymouth/script.so")
    # label.so (Plymouth 22, Bookworm) ; label-pango.so / label-freetype.so (Plymouth 24, Trixie)
    labels = glob.glob("/usr/lib/*/plymouth/label*.so") + glob.glob("/usr/lib/plymouth/label*.so")
    if not plugins or not labels:
        print("vyperos_splash : modules Plymouth script / label absents (paquet plymouth-label), rien a faire")
        return 0
    actuel = theme_actuel()
    if actuel == "volumic-inverse":
        print("vyperos_splash : theme volumic-inverse conserve (ecran retourne)")
        return 0
    # VOLUMIC MODIF (09/12/2026) : logo du depot en priorite. La mise a jour du paquet
    # armbian-plymouth-theme remet le logo Armbian dans le theme armbian, et il etait recopie ici.
    logo = LOGO_DEPOT
    if not os.path.isfile(logo):
        logo = os.path.join(SOURCE_IMAGES, "watermark.png")
    images = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ANIMATION, "throbber-*.png")))
    if not os.path.isfile(logo) or not images:
        print("vyperos_splash : logo ou animation absents, rien a faire")
        return 0
    lg = langue()
    change = False
    # police + initramfs
    if os.path.isfile(POLICE_SRC):
        change |= ecrire_si_change(POLICE_DST, open(POLICE_SRC, "rb").read())
    change |= ecrire_si_change(HOOK, HOOK_TXT, 0o755)
    # images (logo et animation de la machine) + script
    change |= ecrire_si_change(os.path.join(DOSSIER_THEME, "watermark.png"), open(logo, "rb").read())
    if os.path.isfile(ICONE_FIN):
        change |= ecrire_si_change(os.path.join(DOSSIER_THEME, "alimentation.png"), open(ICONE_FIN, "rb").read())
    for nom in images:
        change |= ecrire_si_change(os.path.join(DOSSIER_THEME, nom), open(os.path.join(ANIMATION, nom), "rb").read())
    change |= ecrire_si_change(os.path.join(DOSSIER_THEME, THEME + ".plymouth"), FICHIER_THEME)
    change |= ecrire_si_change(os.path.join(DOSSIER_THEME, THEME + ".script"), script_theme(lg, images))
    # textes des messages, outil, fin d'arret, service (pas besoin de reconstruire l'initramfs)
    for cle, trad in T.items():
        ecrire_si_change(os.path.join(TEXTES, cle + ".txt"), trad.get(lg, trad["en"]) + "\n")
    ecrire_si_change(OUTIL, OUTIL_TXT, 0o755)
    ecrire_si_change(FIN_ARRET, FIN_ARRET_TXT, 0o755)
    if ecrire_si_change(SERVICE, SERVICE_TXT):
        subprocess.run(["systemctl", "daemon-reload"])
        subprocess.run(["systemctl", "enable", "vyperos-splash-arret.service"], capture_output=True)
    if change or actuel != THEME or not initramfs_ok():
        print("vyperos_splash : theme %s (langue %s) installe, reconstruction de l'initramfs..." % (THEME, lg))
        subprocess.run([OUTIL, "message", "maj_systeme"], capture_output=True)
        subprocess.run(["plymouth-set-default-theme", THEME])
        # -u -t -k <noyau> : « plymouth-set-default-theme -R » (update-initramfs -u) ne fait rien
        # quand /var/lib/initramfs-tools est absent (image Armbian Trixie de l'IDRE)
        r = subprocess.run(["update-initramfs", "-u", "-t", "-k", os.uname().release])
        ok = initramfs_ok()
        print("vyperos_splash : termine (code %d, theme %s dans l'initramfs)" % (r.returncode, "present" if ok else "ABSENT"))
        return r.returncode
    return 0


def initramfs_ok():
    # Le theme est-il vraiment dans l'initramfs du noyau en cours ? (verifie une fois par initramfs)
    img = "/boot/initrd.img-" + os.uname().release
    if not os.path.isfile(img):
        return True
    st = os.stat(img)
    cle = "%d %d %s\n" % (int(st.st_mtime), st.st_size, THEME)
    marque = os.path.join(TEXTES, "initramfs.ok")
    try:
        if open(marque).read() == cle:
            return True
    except OSError:
        pass
    r = subprocess.run(["lsinitramfs", img], capture_output=True, text=True)
    if r.returncode != 0:
        return True
    if "themes/%s/%s.plymouth" % (THEME, THEME) not in r.stdout:
        return False
    try:
        os.makedirs(TEXTES, exist_ok=True)
        open(marque, "w").write(cle)
    except OSError:
        pass
    return True


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "install":
        sys.exit(installer())
    if len(sys.argv) > 1 and sys.argv[1] == "script":   # apercu du script genere
        print(script_theme(langue(), ["throbber-0000.png"]))
        sys.exit(0)
    print(__doc__ or "usage : vyperos_splash.py install")
    sys.exit(1)
