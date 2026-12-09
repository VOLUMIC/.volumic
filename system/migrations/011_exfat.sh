#!/bin/bash
# Migration 011 (17/11/2026) : cles USB en exFAT. Le noyau 4.19 des cartes n'a pas de module exfat :
# seules FAT32 et NTFS (ntfs-3g) etaient lues. Installe exfat-fuse (lecture/ecriture exFAT par FUSE,
# "mount" le choisit seul grace a /sbin/mount.exfat). Sans effet sur un noyau qui gere deja exFAT
# (noyau 6.1 de dev2). Sans internet : relancee au demarrage suivant.
# Le paquet bullseye ne fournit que /sbin/mount.exfat-fuse : le lien /sbin/mount.exfat est ajoute
# pour que "mount" (detection automatique du type) l'utilise.
if grep -qw exfat /proc/filesystems || modprobe -n exfat >/dev/null 2>&1; then exit 0; fi
if ! dpkg -s exfat-fuse >/dev/null 2>&1; then
ping -q -c 1 -W 3 deb.debian.org >/dev/null 2>&1 || ping -q -c 1 -W 3 8.8.8.8 >/dev/null 2>&1 || exit 1
while fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1; do sleep 2; done
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq exfat-fuse >/dev/null 2>&1 || {
	apt-get update -qq >/dev/null 2>&1
	DEBIAN_FRONTEND=noninteractive apt-get install -y -qq exfat-fuse >/dev/null 2>&1 || exit 1
}
fi
[ -e /sbin/mount.exfat ] || ln -s mount.exfat-fuse /sbin/mount.exfat
[ -x /sbin/mount.exfat ] || exit 1
exit 0
