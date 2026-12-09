#!/bin/bash
# =============================================================================
# VyperOS - entretien du systeme lance SEULEMENT quand la machine est au repos
# Remplace les minuteries Debian (logrotate, fstrim...) qui se rattrapaient au demarrage,
# en meme temps que Klipper, des que la machine avait ete eteinte a l'heure prevue.
# Lance toutes les heures par vyperos-maintenance.timer (premier passage 30 min apres le
# demarrage). Une tache n'est lancee que si elle est due ET la machine au repos (aucune
# impression, en cours ou en pause, aucune commande en cours, aucune mise a jour).
# =============================================================================
{
DOSSIER=/var/lib/vyperos/maintenance
mkdir -p "$DOSSIER"

au_repos() {
	# mise a jour VyperOS en cours (scripts lances par "bash <chemin>/<script>.sh")
	pgrep -f "^(/usr)?(/bin/)?bash ([^ ]*/)?(vyperos_update|update_[a-z]+|system_update)\.sh" >/dev/null && return 1
	pgrep -x "apt|apt-get|dpkg|unattended-upgr" >/dev/null && return 1
	local INFO ETAT
	INFO=$(curl -s -m 5 http://127.0.0.1:7125/server/info 2>/dev/null)
	[ -n "$INFO" ] || return 1                                          # Moonraker ne repond pas : on attend
	echo "$INFO" | grep -qE '"klippy_state": *"ready"' || return 0      # Klipper arrete ou en erreur : rien ne bouge
	ETAT=$(curl -s -m 5 "http://127.0.0.1:7125/printer/objects/query?print_stats=state&idle_timeout=state" 2>/dev/null)
	[ -n "$ETAT" ] || return 1
	echo "$ETAT" | grep -qE '"state": *"(printing|paused)"' && return 1 # impression en cours ou en pause
	echo "$ETAT" | grep -q '"state": *"Printing"' && return 1           # commande en cours (chauffe, mouvement, macro)
	return 0
}

# due <tache> <periode en secondes> : jamais faite, periode depassee, ou date d'avance (horloge fausse
# sans reseau : la machine n'a pas d'horloge sauvegardee)
due() {
	local f="$DOSSIER/$1" age
	[ -f "$f" ] || return 0
	age=$(( $(date +%s) - $(stat -c %Y "$f") ))
	[ "$age" -ge "$2" ] || [ "$age" -lt -86400 ]
}

tache() {   # tache <nom> <periode> <unite systemd>
	due "$1" "$2" || return 0
	au_repos || { echo "$1 : machine occupee, reporte"; return 0; }
	echo "$1 : lancement"
	systemctl start "$3"
	touch "$DOSSIER/$1"
}

tache logrotate 86400  logrotate.service   # rotation des journaux : 1 fois par jour
tache fstrim    604800 fstrim.service      # liberation des blocs de la carte SD / eMMC : 1 fois par semaine
exit 0
}
