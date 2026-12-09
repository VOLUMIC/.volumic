#!/bin/bash
# Migration 010 (16/11/2026) : interrupteurs des peripheriques (sondes de protection et ambiante,
# accelerometre, detection de porte) dans Mainsail. Ajoute l'inclusion du fichier genere
# vyperos_peripheriques.conf a moonraker.conf et active le service vyperos-peripheriques
# (le fichier du service est installe par system_files.list).
CONF=/home/Volumic/printer_data/config/moonraker.conf
INC=/home/Volumic/printer_data/config/vyperos_peripheriques.conf
[ -f /etc/systemd/system/vyperos-peripheriques.service ] || exit 1
[ -f "$CONF" ] || exit 0
if ! grep -q '^\[include vyperos_peripheriques.conf\]' "$CONF"; then
	cp -p "$CONF" "$CONF.avant-peripheriques"
	# Fichier vide en attendant le service (Moonraker refuse une inclusion absente)
	[ -f "$INC" ] || { printf '# VyperOS : genere par peripheriques.py\n' > "$INC"; chown Volumic:Volumic "$INC"; }
	printf '\n[include vyperos_peripheriques.conf]\n' >> "$CONF"
	chown Volumic:Volumic "$CONF"
fi
systemctl daemon-reload
systemctl enable --now vyperos-peripheriques.service >/dev/null 2>&1
exit 0
