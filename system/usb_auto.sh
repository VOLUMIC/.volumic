#!/bin/bash
# =============================================================================
# VyperOS - cles USB : montage automatique en lecture seule pour l'ecran
#   usb_auto.sh add <kdev>      systeme de fichiers USB apparu (udev)
#   usb_auto.sh disque <kdev>   disque USB apparu (udev) : signale une cle illisible
#                               (format non reconnu) si aucune partition n'a pu etre lue
#   usb_auto.sh remove <kdev>   peripherique retire (udev)
#   usb_auto.sh nettoyer        au demarrage : anciens points de montage vides retires,
#                               cles deja branchees montees (evenement udev rejoue)
# Lance par udev via systemd-run (udev a son propre espace de montage) avec KillMode=process
# (les montages FUSE exFAT / NTFS doivent survivre a la fin du script).
#
# La cle est montee dans /media/vyperos/USB (/media/vyperos/USB 2 pour une deuxieme cle),
# HORS de printer_data/gcodes : Moonraker ne la voit pas (il analysait chaque fichier de la
# cle avant de la signaler : affichage tres lent ou absent) et on ne peut pas imprimer depuis
# la cle. L'ecran (panneau des fichiers) lit l'etat publie dans /run/vyperos-usb/<kdev> :
#   etat=detection|montee|erreur  nom=USB|USB 2  label=...  type=vfat|exfat|ntfs...
# controle_usb.sh retrouve la cle par son peripherique et la remonte en ecriture au besoin.
# =============================================================================
BASE=/media/vyperos
ETAT=/run/vyperos-usb
U=$(id -u Volumic 2>/dev/null || echo 1000)
G=$(id -g Volumic 2>/dev/null || echo 1000)
log() { logger -t vyperos-usb "$*"; }
mkdir -p "$BASE" "$ETAT"
chmod 755 "$BASE" "$ETAT"

ecrire_etat() {  # <kdev> <etat> <nom> [type] [label]
	local f="$ETAT/$1"
	printf 'etat=%s\nnom=%s\ntype=%s\nlabel=%s\n' "$2" "$3" "$4" "$5" > "$ETAT/.$1.tmp" && \
		chmod 644 "$ETAT/.$1.tmp" && mv -f "$ETAT/.$1.tmp" "$f"
}
nom_de() { sed -n 's/^nom=//p' "$ETAT/$1" 2>/dev/null; }
nom_libre() {
	local N f pris
	for N in "USB" "USB 2"; do
		pris=0
		for f in "$ETAT"/*; do
			[ -f "$f" ] && [ "$(sed -n 's/^nom=//p' "$f")" = "$N" ] && pris=1
		done
		mountpoint -q "$BASE/$N" && pris=1
		[ $pris -eq 0 ] && { echo "$N"; return 0; }
	done
	return 1
}

monter() {
	local K="$1" DEV="/dev/$1" TYPE LABEL MT OPT N i
	[ -b "$DEV" ] || return 0
	[ -e "$ETAT/$K" ] && return 0
	findmnt -rn --source "$DEV" >/dev/null 2>&1 && return 0   # deja monte ailleurs
	for i in 1 2 3; do
		TYPE=$(blkid -o value -s TYPE "$DEV" 2>/dev/null)
		[ -n "$TYPE" ] && break
		sleep 0.5
	done
	LABEL=$(blkid -o value -s LABEL "$DEV" 2>/dev/null | tr -d '\n=')
	# carte electronique en mode chargeur (RP2040 BOOTSEL, UF2...) : ce n'est pas une cle
	case "$LABEL" in RPI-RP2|*BOOT*UF2*) return 0 ;; esac
	case "$TYPE" in swap|LVM2_member|crypto_LUKS|linux_raid_member) return 0 ;; esac
	N=$(nom_libre) || { log "$DEV : deja deux cles"; return 0; }
	ecrire_etat "$K" detection "$N" "$TYPE" "$LABEL"
	MT="$TYPE"
	case "$TYPE" in
		vfat) OPT="ro,uid=$U,gid=$G,umask=022,utf8" ;;
		exfat) OPT="ro,uid=$U,gid=$G,umask=022" ;;
		ntfs|ntfs3)
			OPT="ro,uid=$U,gid=$G,umask=022"
			# pilote noyau ntfs3 (Debian 13) sinon ntfs-3g (FUSE, Debian 11)
			if grep -qw ntfs3 /proc/filesystems || modprobe -n ntfs3 >/dev/null 2>&1; then MT=ntfs3
			elif command -v ntfs-3g >/dev/null; then MT=ntfs-3g; fi ;;
		"") ecrire_etat "$K" erreur "$N" "" "$LABEL"; log "$DEV : format non reconnu"; return 0 ;;
		*) OPT="ro" ;;
	esac
	mkdir -p "$BASE/$N"
	if mount -t "$MT" -o "$OPT" "$DEV" "$BASE/$N" 2>/dev/null || mount -o "$OPT" "$DEV" "$BASE/$N" 2>/dev/null; then
		if [ -e "$BASE/$N/INFO_UF2.TXT" ]; then   # chargeur UF2 d'une carte electronique
			umount "$BASE/$N"; rmdir "$BASE/$N" 2>/dev/null; rm -f "$ETAT/$K"
			log "$DEV : chargeur UF2 ignore"
			return 0
		fi
		ecrire_etat "$K" montee "$N" "$TYPE" "$LABEL"
		log "$DEV ($TYPE) monte en lecture seule sur $BASE/$N"
		return 0
	fi
	rmdir "$BASE/$N" 2>/dev/null
	ecrire_etat "$K" erreur "$N" "$TYPE" "$LABEL"
	log "montage impossible de $DEV ($TYPE)"
	return 1
}

demonter() {
	local K="$1" N
	[ -f "$ETAT/$K" ] || return 0
	N=$(nom_de "$K")
	if [ -n "$N" ] && mountpoint -q "$BASE/$N"; then
		umount -l "$BASE/$N" 2>/dev/null
	fi
	[ -n "$N" ] && rmdir "$BASE/$N" 2>/dev/null
	rm -f "$ETAT/$K"
	log "/dev/$K retiree ($N)"
}

disque() {  # disque USB : signaler une cle dont aucune partition n'est lisible
	local K="$1" f
	[ "$(udevadm info -q property -n "/dev/$K" 2>/dev/null | sed -n 's/^ID_VENDOR_ID=//p')" = "2e8a" ] && return 0  # RP2040
	[ "$(cat "/sys/block/$K/size" 2>/dev/null || echo 0)" -gt 0 ] || return 0   # lecteur de carte vide
	sleep 6
	[ -b "/dev/$K" ] || return 0
	for f in "$ETAT/$K" "$ETAT/$K"[0-9]*; do [ -e "$f" ] && return 0; done
	findmnt -rn -o SOURCE | grep -q "^/dev/$K" && return 0
	N=$(nom_libre) || return 0
	ecrire_etat "$K" erreur "$N" "" ""
	log "/dev/$K : aucune partition lisible"
}

case "$1" in
	add) monter "$2" ;;
	disque) disque "$2" ;;
	remove)
		demonter "$2"
		for f in "$ETAT/$2"[0-9]*; do [ -e "$f" ] && demonter "$(basename "$f")"; done ;;
	nettoyer)
		for D in "$BASE"/* /home/Volumic/printer_data/gcodes/USB "/home/Volumic/printer_data/gcodes/USB 2"; do
			[ -d "$D" ] && ! mountpoint -q "$D" && rmdir "$D" 2>/dev/null
		done
		# cles deja branchees : evenement "add" rejoue par udev (meme chemin qu'un branchement)
		udevadm trigger --action=add --subsystem-match=block --property-match=ID_BUS=usb ;;
	*) echo "usage : $0 add|disque|remove <kdev> | nettoyer" >&2; exit 2 ;;
esac
exit 0
