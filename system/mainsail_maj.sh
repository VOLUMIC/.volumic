#!/bin/bash
# =============================================================================
# VyperOS - mise a jour de Mainsail sans risque (appelee par vyperos_update.sh et update_mainsail.sh)
# Avant : le dossier ~/mainsail etait vide avant le telechargement ; si le telechargement ou la
# decompression echouait, l'interface web ne repondait plus (nginx 503).
# Maintenant : telechargement et decompression dans un dossier temporaire, controle de l'archive
# et du contenu (index.html + assets), puis echange des dossiers. En cas d'echec, l'ancienne
# version reste en place, intacte.
# Codes de sortie : 0 = mis a jour, 1 = echec (ancienne version conservee)
# =============================================================================
{
URL="${MAINSAIL_URL:-https://github.com/mainsail-crew/mainsail/releases/latest/download/mainsail.zip}"
DEST=/home/Volumic/mainsail
IMG=/home/Volumic/printer_data/config/.volumic/system/img
TMP=$(mktemp -d /home/Volumic/.mainsail_maj.XXXXXX) || { echo "Mainsail : dossier temporaire impossible"; exit 1; }
echec() { echo "Mainsail : $1 - ancienne version conservee"; rm -rf "$TMP"; exit 1; }

wget -q -T 60 -t 3 -O "$TMP/mainsail.zip" "$URL" || echec "telechargement impossible"
[ -s "$TMP/mainsail.zip" ] || echec "archive vide"
unzip -tq "$TMP/mainsail.zip" >/dev/null 2>&1 || echec "archive endommagee"
unzip -q "$TMP/mainsail.zip" -d "$TMP/nouveau" || echec "decompression impossible (espace disque ?)"
[ -s "$TMP/nouveau/index.html" ] && [ -d "$TMP/nouveau/assets" ] || echec "contenu de l'archive incomplet"

# Reglages conserves (config.json) et images VOLUMIC
[ -f "$DEST/config.json" ] && cp -f "$DEST/config.json" "$TMP/nouveau/config.json"
if [ -d "$IMG" ]; then
	mkdir -p "$TMP/nouveau/img/icons" "$TMP/nouveau/img/themes"
	cp -f "$IMG"/icons/*.* "$TMP/nouveau/img/icons/" 2>/dev/null
	cp -f "$IMG"/themes/*.* "$TMP/nouveau/img/themes/" 2>/dev/null
	cp -f "$IMG"/*.* "$TMP/nouveau/img/" 2>/dev/null
fi
chown -R Volumic:Volumic "$TMP/nouveau" 2>/dev/null
chmod 755 "$TMP/nouveau"

# Echange : l'ancienne version n'est supprimee qu'une fois la nouvelle en place
rm -rf "$DEST.ancien"
if [ -d "$DEST" ]; then
	mv "$DEST" "$DEST.ancien" || echec "ancienne version non deplacable"
fi
if mv "$TMP/nouveau" "$DEST"; then
	rm -rf "$DEST.ancien" "$TMP"
	echo "Mainsail : mis a jour ($(cat "$DEST/.version" 2>/dev/null))"
	exit 0
fi
# Retour a l'ancienne version
[ -d "$DEST.ancien" ] && mv "$DEST.ancien" "$DEST"
echec "mise en place impossible"
}
