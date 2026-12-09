#!/bin/bash
# =============================================================================
# VyperOS - mise a jour systeme, lancee au demarrage par system.sh (en root)
#   system_update.sh          : complet (apres une mise a jour complete, repere sys1 absent)
#                               fichiers systeme + migrations + paquets apt
#   system_update.sh --files  : fichiers systeme + migrations seulement
#                               (au demarrage qui suit une nouvelle version du depot)
# REGLE : tout fichier systeme hors ~/VyperOS et .volumic est installe ici,
# via system_files.list (fichiers communs) ou system/migrations/ (fichiers propres
# a chaque machine). Jamais de modification a la main sur les machines.
# =============================================================================
{
SYS=/home/Volumic/printer_data/config/.volumic/system
VY=/home/Volumic/VyperOS
FILES_ONLY=0
[ "$1" = "--files" ] && FILES_ONLY=1
echo "=== system_update.sh $(date '+%F %T') ${1:-complet}"

# --- 1) Fichiers systeme communs (system_files.list) -------------------------
trim() {
	local v="$1"
	v="${v#"${v%%[![:space:]]*}"}"
	v="${v%"${v##*[![:space:]]}"}"
	printf '%s' "$v"
}
install_system_files() {
	local list="$SYS/system_files.list" src dst mode owner post tmp changed=""
	[ -f "$list" ] || return 0
	while IFS='|' read -r src dst mode owner post; do
		src=$(trim "$src")
		case "$src" in ""|\#*) continue ;; esac
		dst=$(trim "$dst"); mode=$(trim "$mode"); owner=$(trim "$owner"); post=$(trim "$post")
		if [ ! -f "$SYS/$src" ]; then echo "  absent du depot : $src"; continue; fi
		if [ -f "$dst" ] && cmp -s "$SYS/$src" "$dst"; then continue; fi
		if [ "$post" = "sudoers" ] && ! visudo -cf "$SYS/$src" >/dev/null 2>&1; then
			echo "  REFUSE (sudoers invalide) : $src"; continue
		fi
		mkdir -p "$(dirname "$dst")"
		tmp="$dst.vyperos_new"
		if cp -f "$SYS/$src" "$tmp"; then
			[ -n "$mode" ] && chmod "$mode" "$tmp" 2>/dev/null
			[ -n "$owner" ] && chown "$owner" "$tmp" 2>/dev/null
			mv -f "$tmp" "$dst" && echo "  installe : $dst"
			case " $changed " in *" $post "*) ;; *) changed="$changed $post" ;; esac
		else
			rm -f "$tmp"; echo "  ECHEC copie : $dst"
		fi
	done < "$list"
	for post in $changed; do
		case "$post" in
			udev) udevadm control --reload-rules && udevadm trigger ;;
			plymouth)
				# Theme en cours conserve (ex. volumic-inverse des ULTRA Performance, regenere avec le nouveau logo)
				THEME=$(plymouth-set-default-theme 2>/dev/null)
				if [ "$THEME" = "volumic-inverse" ] && [ -f "$SYS/ecran_ultra_perf.sh" ]; then
					bash "$SYS/ecran_ultra_perf.sh" theme
				elif [ "$THEME" = "vyperos" ]; then
					python3 "$SYS/splash/vyperos_splash.py" install   # theme VyperOS : nouveau logo recopie
				else
					plymouth-set-default-theme -R "${THEME:-armbian}"
				fi ;;
			systemd) systemctl daemon-reload ;;
		esac
	done
}

# --- 2) Migrations (system/migrations/NNN_*.sh, une seule fois par machine) --
run_migrations() {
	local done_file="$VY/.migrations_done" m name
	touch "$done_file"
	for m in "$SYS"/migrations/[0-9]*.sh; do
		[ -f "$m" ] || continue
		name=$(basename "$m")
		grep -qxF "$name" "$done_file" && continue
		if bash "$m"; then
			echo "$name" >> "$done_file"; echo "  migration faite : $name"
		else
			echo "  migration en ECHEC : $name (relancee au prochain demarrage)"
		fi
	done
}

# --- Ecran pendant une mise a jour complete (09/12/2026) ---------------------
# Plusieurs minutes au premier demarrage apres une mise a jour : il faut qu'on voie que la
# machine travaille. Ecran de demarrage VyperOS present : message et avancement sur la ligne
# du bas (le logo et l'animation restent). Sinon (premiere mise a jour depuis une ancienne
# version, theme pas encore installe) : page texte sur tty3 rafraichie chaque seconde
# (etape en cours, barre animee, temps ecoule, derniere ligne d'activite).
OUTIL_SPLASH=/usr/local/bin/vyperos-splash
SPLASH=0
ECRAN_DRAPEAU=/tmp/vyperos_ecran_maj
ECRAN_ETAPE=/tmp/vyperos_ecran_etape
ECRAN_PID=""
etape_ecran() { echo "$1|$2" > "$ECRAN_ETAPE" 2>/dev/null; echo "--- etape $1 : $2"; }
ecran_texte_arreter() {
	local vt
	rm -f "$ECRAN_DRAPEAU"
	[ -n "$ECRAN_PID" ] && wait "$ECRAN_PID" 2>/dev/null
	printf '\033[2J\033[H\033[?25h' > /dev/tty3 2>/dev/null
	setfont -C /dev/tty3 2>/dev/null || true   # police par defaut de la console
	vt=$(ps -o tty= -C Xorg 2>/dev/null | sed -n 's/^ *tty\([0-9][0-9]*\).*/\1/p' | head -1)
	[ -n "$vt" ] || vt=$VT_AVANT
	if [ -n "$vt" ] && [ "$vt" != "3" ]; then chvt "$vt" 2>/dev/null || true; fi
}
ecran_texte_demarrer() {
	local f
	plymouth quit 2>/dev/null || true
	VT_AVANT=$(fgconsole 2>/dev/null)
	for f in Lat15-TerminusBold32x16 Uni3-TerminusBold32x16 Lat15-TerminusBold28x14 Uni3-TerminusBold28x14; do
		if [ -f "/usr/share/consolefonts/$f.psf.gz" ]; then
			setfont -C /dev/tty3 "/usr/share/consolefonts/$f.psf.gz" 2>/dev/null
			break
		fi
	done
	chvt 3 2>/dev/null || true
	touch "$ECRAN_DRAPEAU"
	(
		debut=$(cut -d. -f1 /proc/uptime); i=0
		printf '\033[2J\033[?25l' > /dev/tty3
		while [ -f "$ECRAN_DRAPEAU" ]; do
			e=$(cat "$ECRAN_ETAPE" 2>/dev/null); num=${e%%|*}; txt=${e#*|}
			dt=$(( $(cut -d. -f1 /proc/uptime) - debut ))
			p=$(( i % 20 ))
			barre="$(printf '%*s' "$p" '' | tr ' ' '-')####$(printf '%*s' $((19 - p)) '' | tr ' ' '-')"
			act=$(tail -n 1 "$VY/lastsysupdate.log" 2>/dev/null | tr -d '\r\033' | cut -c1-56)
			printf '\033[H\n\n  MISE A JOUR DE VYPEROS\n  Ne pas eteindre la machine\n  (update in progress - do not switch off)\n\n  Etape %s : %s\033[K\n\n  [%s]  %d min %02d s\033[K\n\n  Duree : jusqu a 10 minutes environ\033[K\n\n  %s\033[K\033[J' \
				"$num" "$txt" "$barre" $((dt / 60)) $((dt % 60)) "$act" > /dev/tty3 2>/dev/null
			i=$((i + 1)); sleep 1
		done
	) &
	ECRAN_PID=$!
	trap ecran_texte_arreter EXIT
}
if [ $FILES_ONLY -eq 0 ]; then
	if [ -x "$OUTIL_SPLASH" ] && [ "$(plymouth-set-default-theme 2>/dev/null)" = "vyperos" ] \
			&& "$OUTIL_SPLASH" message maj_systeme paquets; then
		SPLASH=1
		trap '"$OUTIL_SPLASH" effacer 2>/dev/null' EXIT
	else
		ecran_texte_demarrer
	fi
fi

etape_ecran "1/4" "fichiers du systeme"
install_system_files
etape_ecran "2/4" "reglages de la machine"
run_migrations

# --- 3) Copies d'execution VyperOS et reglages ------------------------------
cp -u -f /home/Volumic/printer_data/config/.volumic/updater/*.* /home/Volumic/VyperOS/updater
cp -f /home/Volumic/printer_data/config/.volumic/system/*.sh /home/Volumic/VyperOS
HKS=/home/Volumic/VyperOS/ksconf_merge.sh; [ -f "$HKS" ] || HKS=/home/Volumic/printer_data/config/.volumic/system/ksconf_merge.sh; bash "$HKS"  # KlipperScreen.conf : menus du depot + reglages client conserves
sudo chmod +x /home/Volumic/VyperOS/updater/*.sh
sudo chmod +x /home/Volumic/VyperOS/*.sh
# Base Moonraker : proprietaire Volumic, lecture/ecriture pour lui seul (plus de 666)
sudo chown Volumic:Volumic /home/Volumic/printer_data/database/moonraker-sql.db* 2>/dev/null || true
sudo chmod 644 /home/Volumic/printer_data/database/moonraker-sql.db* 2>/dev/null || true

# --- 4) Paquets systeme (seulement apres une mise a jour complete) ---------
if [ $FILES_ONLY -eq 1 ]; then
	echo "=== fin (fichiers seulement)"
	exit 0
fi
etape_ecran "3/4" "paquets du systeme"
sudo killall unattended-upgrades 2>/dev/null || true # Liberer les locks eventuels
sudo dpkg --configure -a 2>/dev/null || true   # installation interrompue (coupure) : terminee avant tout
while sudo fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1; do
	sleep 2
done
# Mise a jour
sudo apt-get update -qq
if [ $SPLASH -eq 1 ]; then
	# avancement des paquets (telechargement puis installation) sur l'ecran de demarrage
	# (sans sudo : sudo ferme le canal 3 ; ce script tourne deja en root au demarrage)
	DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -qq --fix-missing -o APT::Status-Fd=3 \
		3> >(dernier=""; while IFS=: read -r type paquet pct reste; do
			case "$type" in pmstatus|dlstatus)
				p=${pct%%.*}
				[ "$p" != "$dernier" ] && { dernier=$p; "$OUTIL_SPLASH" message maj_systeme paquets "$p"; } ;;
			esac
		done)
else
	sudo DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -qq --fix-missing
fi
# Finaliser
sudo dpkg --configure -a
sudo apt-get install -f -y
# VOLUMIC MODIF (09/12/2026) : un paquet peut remplacer un fichier VOLUMIC (ex. armbian-plymouth-theme
# et le logo du demarrage) : fichiers systeme reinstalles apres les paquets
install_system_files
# Verifier que dpkg est vraiment fini
while sudo fuser /var/lib/dpkg/lock >/dev/null 2>&1; do
	sleep 1
done
# Dependances Python des logiciels : une mise a jour lancee par une ancienne version ne les installe pas
if ping -q -c 1 -W 3 8.8.8.8 >/dev/null 2>&1; then   # sans reseau, pip attendrait longtemps
	[ $SPLASH -eq 1 ] && "$OUTIL_SPLASH" message maj_systeme logiciels
	for m in klipper moonraker KlipperScreen; do
		etape_ecran "4/4" "logiciels ($m)"
		bash "$SYS/deps_python.sh" "$m"
	done
fi
echo "=== fin"
}
