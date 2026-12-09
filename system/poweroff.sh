#!/bin/bash
# VyperOS - LED eteintes, arret des services puis page « Vous pouvez maintenant eteindre electriquement
# votre imprimante 3D » (icone Alimentation + texte en gros, theme Plymouth vyperos, 20/11/2026).
# Repli en texte sur la console si Plymouth n'est pas disponible (theme volumic-inverse, pas de Plymouth).

printf "\033[2J\033[H" > /dev/tty1

# LED eteintes (toutes les LED declarees : led, neopixel, dotstar, pca9533, pca9632), avant l'arret des services
python3 - <<'PY' 2>/dev/null || true
import json, urllib.parse, urllib.request
U = "http://127.0.0.1:7125"
try:
    objets = json.load(urllib.request.urlopen(U + "/printer/objects/list", timeout=3))["result"]["objects"]
except Exception:
    objets = []
for o in objets:
    t, _, nom = o.partition(" ")
    if nom and t in ("led", "neopixel", "dotstar", "pca9533", "pca9632"):
        g = 'SET_LED LED="%s" RED=0 GREEN=0 BLUE=0 WHITE=0 SYNC=0 TRANSMIT=1' % nom
        try:
            urllib.request.urlopen(urllib.request.Request(
                U + "/printer/gcode/script?script=" + urllib.parse.quote(g), method="POST"), timeout=5)
            print("LED eteinte :", nom)
        except Exception as e:
            print("LED", nom, ":", e)
PY
sleep 1

systemctl stop moonraker 2>/dev/null || true
systemctl stop KlipperScreen 2>/dev/null || true
systemctl stop klipper 2>/dev/null || true
sync

if [ -x /usr/local/bin/vyperos-splash ] && /usr/local/bin/vyperos-splash ecran-eteindre 2>/dev/null; then
	echo "page d'arret affichee (Plymouth)"
else
	plymouth quit 2>/dev/null || true
	T=$(cat /etc/vyperos/splash/eteindre.txt 2>/dev/null)
	[ -n "$T" ] || T="Vous pouvez maintenant éteindre électriquement votre imprimante 3D"
	printf "\033[2J\033[H" > /dev/tty1
	printf "\n\n\n\n\n" > /dev/tty1
	echo "                                                       VOLUMIC VyperOS" > /dev/tty1
	echo "                                                       ---------------" > /dev/tty1
	printf "\n\n\n\n" > /dev/tty1
	echo "                       $T" > /dev/tty1
	echo " " > /dev/tty1
fi

while true; do
	sync
	sleep 30
done
