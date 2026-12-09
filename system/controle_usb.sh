#!/bin/bash
# VyperOS - copie d'un rapport de controle de fin de chaine sur la cle USB
#   sudo bash /home/Volumic/VyperOS/controle_usb.sh <dossier du rapport>
# La cle peut deja etre montee en lecture seule par VyperOS (/media/vyperos/USB) :
# elle est alors remontee en ecriture le temps de la copie, puis remise en lecture seule.
{
SRC="$1"
case "$SRC" in /home/Volumic/printer_data/config/controle/*) ;; *) echo "dossier refuse : $SRC" >&2; exit 2 ;; esac
[ -d "$SRC" ] || { echo "rapport introuvable : $SRC" >&2; exit 2; }
PART=$(ls /dev/disk/by-id/usb-*-part* 2>/dev/null | head -1)
[ -n "$PART" ] || { echo "aucune cle USB" >&2; exit 3; }
DEV=$(readlink -f "$PART")
MNT=$(findmnt -n -o TARGET --source "$DEV" | head -1)
REMONTE=0
if [ -n "$MNT" ]; then
	mount -o remount,rw "$MNT" || { echo "cle en lecture seule" >&2; exit 4; }
	REMONTE=1
else
	MNT=/mnt/vyper_controle_usb
	mkdir -p "$MNT"
	mount -o rw "$DEV" "$MNT" || { echo "montage impossible" >&2; exit 4; }
fi
DEST="$MNT/VOLUMIC_controles/$(basename "$SRC")"
mkdir -p "$DEST" && cp -r "$SRC"/. "$DEST"/
RC=$?
sync
if [ $REMONTE -eq 1 ]; then
	mount -o remount,ro "$MNT"
else
	umount "$MNT"
fi
[ $RC -eq 0 ] && echo "VOLUMIC_controles/$(basename "$SRC")"
exit $RC
}
