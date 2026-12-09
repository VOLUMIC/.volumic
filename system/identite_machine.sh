#!/bin/bash
# =============================================================================
# VyperOS - identifiants propres a chaque machine (lance a chaque demarrage par system.sh, en root)
# Les machines sont installees par copie d'une image : elles avaient toutes le meme
# /etc/machine-id et la meme cle NetworkManager (/var/lib/NetworkManager/secret_key), donc
# les memes adresses IPv6 "stable-privacy" (conflits en boucle sur le reseau : "Too many DAD
# collisions") et le meme identifiant DHCP / journal.
# Le repere ~/VyperOS/.identite_machine contient l'identifiant materiel (numero de serie du
# processeur, sinon adresse MAC eth0) : s'il ne correspond pas a la carte (premiere fois, ou
# carte SD / image recopiee sur une autre machine), les deux identifiants sont regeneres.
# Pris en compte au demarrage suivant (NetworkManager lit sa cle a son lancement).
# =============================================================================
{
VY=/home/Volumic/VyperOS
MARK="$VY/.identite_machine"
HW=$(awk -F': *' '/^Serial/ {print $2; exit}' /proc/cpuinfo 2>/dev/null)
[ -n "$HW" ] && [ "$HW" != "0000000000000000" ] || HW=$(cat /sys/class/net/eth0/address 2>/dev/null)
[ -n "$HW" ] || exit 0
[ "$(cat "$MARK" 2>/dev/null)" = "$HW" ] && exit 0

NEW=$(tr -d '-' < /proc/sys/kernel/random/uuid)
[ ${#NEW} -eq 32 ] && [ "$NEW" != "$(cat /etc/machine-id 2>/dev/null)" ] || { echo "identite_machine : identifiant non genere, inchange"; exit 1; }
echo "$NEW" > /etc/machine-id.vyperos_new && chmod 444 /etc/machine-id.vyperos_new && mv -f /etc/machine-id.vyperos_new /etc/machine-id
# D-Bus : fichier separe sur certaines images (sinon lien vers /etc/machine-id)
if [ -f /var/lib/dbus/machine-id ] && [ ! -L /var/lib/dbus/machine-id ]; then
	cp -f /etc/machine-id /var/lib/dbus/machine-id
fi
# NetworkManager regenere sa cle a son prochain lancement
rm -f /var/lib/NetworkManager/secret_key
echo "$HW" > "$MARK"
chown Volumic:Volumic "$MARK" 2>/dev/null
echo "identite_machine : machine-id et cle NetworkManager regeneres (effet au prochain demarrage)"
exit 0
}
