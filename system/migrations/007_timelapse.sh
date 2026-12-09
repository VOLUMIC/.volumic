#!/bin/bash
# Migration 007 (10/11/2026) : timelapse. Le composant Moonraker est un lien
# ~/moonraker/moonraker/components/timelapse.py -> ~/moonraker-timelapse/component/timelapse.py ;
# le "git clean" de la mise a jour de Moonraker le supprimait (avertissement Moonraker « section
# [timelapse] non analysee », timelapse hors service). Recree le lien et ajoute la section [timelapse]
# a moonraker.conf si elle manque (memes reglages que le parc, timelapse desactive par defaut).
SRC=/home/Volumic/moonraker-timelapse/component/timelapse.py
DST=/home/Volumic/moonraker/moonraker/components/timelapse.py
CONF=/home/Volumic/printer_data/config/moonraker.conf
[ -f "$SRC" ] && [ -d /home/Volumic/moonraker/moonraker/components ] || exit 0
change=0
if [ "$(readlink "$DST")" != "$SRC" ]; then
	ln -sfn "$SRC" "$DST" && chown -h Volumic:Volumic "$DST" && change=1
fi
if [ -f "$CONF" ] && ! grep -q '^\[timelapse\]' "$CONF"; then
	printf '\n[timelapse]\noutput_path: ~/timelapse/\nffmpeg_binary_path: /usr/bin/ffmpeg\nenabled: False\nparkhead: True\npark_travel_speed: 500\nautorender: True\n' >> "$CONF"
	chown Volumic:Volumic "$CONF"; change=1
fi
mkdir -p /home/Volumic/timelapse && chown Volumic:Volumic /home/Volumic/timelapse
[ "$change" = 1 ] && systemctl restart moonraker
exit 0
