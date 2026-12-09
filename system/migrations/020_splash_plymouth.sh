#!/bin/bash
# Migration 020 : ecran de demarrage Plymouth (logo + animation + ligne de messages VyperOS) sur les
# machines qui utilisent le logo fixe du noyau (SV08 / CB1 : /boot/BoardEnv.txt, bootlogo=true).
# Installe plymouth + plymouth-label, remplace le logo du noyau par Plymouth et ajoute « splash quiet »
# aux parametres de demarrage. Le theme VyperOS est ensuite installe par vyperos_splash.py (system.sh).
# Sans effet sur les machines Armbian CB2 / Pi 2 (armbianEnv.txt, Plymouth deja en place).
ENV=/boot/BoardEnv.txt
[ -f "$ENV" ] || exit 0
if ! dpkg -s plymouth >/dev/null 2>&1 || ! dpkg -s plymouth-label >/dev/null 2>&1; then
	ping -q -c 1 -W 3 8.8.8.8 >/dev/null 2>&1 || exit 1   # pas de reseau : nouvel essai au prochain demarrage
	DEBIAN_FRONTEND=noninteractive apt-get install -y -qq plymouth plymouth-label || exit 1
fi
mkdir -p /home/Volumic/VyperOS/sauvegardes
[ -f /home/Volumic/VyperOS/sauvegardes/BoardEnv.txt.avant_020 ] || cp "$ENV" /home/Volumic/VyperOS/sauvegardes/BoardEnv.txt.avant_020
[ -f /boot/BoardEnv.txt.avant_020 ] || cp "$ENV" /boot/BoardEnv.txt.avant_020
chown -R Volumic:Volumic /home/Volumic/VyperOS/sauvegardes 2>/dev/null
python3 - "$ENV" <<'PYMIG'
import re, sys
p = sys.argv[1]
s = open(p, encoding="utf-8", errors="replace").read()
o = s
s = re.sub(r"(?m)^bootlogo=true[ \t]*$", "bootlogo=false", s)
args = "splash quiet loglevel=1 plymouth.ignore-serial-consoles vt.global_cursor_default=0".split()
m = re.search(r"(?m)^extraargs=(.*)$", s)
if m:
    cur = m.group(1).split()
    noms = [c.split("=")[0] for c in cur]
    ajout = [a for a in args if a.split("=")[0] not in noms]
    if ajout:
        s = s[:m.start()] + "extraargs=" + " ".join(cur + ajout) + s[m.end():]
else:
    s = s.rstrip("\n") + "\nextraargs=" + " ".join(args) + "\n"
if s != o:
    open(p, "w", encoding="utf-8").write(s)
    print("BoardEnv.txt : logo du noyau remplace par Plymouth (splash quiet)")
PYMIG
sync
exit 0
