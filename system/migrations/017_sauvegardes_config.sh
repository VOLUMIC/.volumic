#!/bin/bash
# Migration 017 : copies de sauvegarde (moonraker.conf.avant_002, printer.cfg.avant_003...) rangees
# dans ~/VyperOS/sauvegardes : elles encombraient le dossier de configuration visible dans Mainsail.
# A partir d'ici, toute sauvegarde va directement dans ~/VyperOS/sauvegardes (voir README.txt).
CFG=/home/Volumic/printer_data/config
DEST=/home/Volumic/VyperOS/sauvegardes
mkdir -p "$DEST"
for f in "$CFG"/*.avant_* "$CFG"/*.avant-* "$CFG"/*.bak_door; do
	[ -f "$f" ] || continue
	n=$(basename "$f"); [ -e "$DEST/$n" ] && n="$n.$(date +%Y%m%d%H%M%S)"
	mv -f "$f" "$DEST/$n"
done
chown -R Volumic:Volumic "$DEST"
exit 0
