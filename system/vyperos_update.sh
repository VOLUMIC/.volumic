#!/bin/bash
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
###############################################################
# =============================================================================
# VyperOS - mise a jour complete (lancee par l'ecran en root : sudo systemd-run bash ...)
#
# Les 16 Ko de '#' ci-dessus sont VOLONTAIRES, ne pas les retirer : les anciennes versions
# (scripts sans { }) copient ce fichier par-dessus le script en cours d'execution ; bash
# reprend alors la lecture au meme octet du nouveau fichier. Il tombe dans ces lignes de
# commentaire (sans effet), puis sur le test ci-dessous qui relance la mise a jour proprement.
# =============================================================================

# Lance en Volumic = ancienne version qui continue apres avoir copie ce fichier : relance en
# root (regle sudo sans mot de passe des anciennes images), sinon redemarrage pour que la
# mise a jour systeme se termine au demarrage (system.sh).
if [ "$(id -u)" != "0" ]; then
	LOG_RELANCE=/home/Volumic/VyperOS/vyperos_lastupdate.log
	echo "=== $(date '+%F %T') relance par une ancienne version : mise a jour en root" >> "$LOG_RELANCE" 2>/dev/null
	if sudo -n -l /home/Volumic/VyperOS/vyperos_update.sh >/dev/null 2>&1; then
		exec sudo -n /home/Volumic/VyperOS/vyperos_update.sh >> "$LOG_RELANCE" 2>&1
	elif sudo -n -l /bin/bash /home/Volumic/VyperOS/vyperos_update.sh >/dev/null 2>&1; then
		exec sudo -n /bin/bash /home/Volumic/VyperOS/vyperos_update.sh >> "$LOG_RELANCE" 2>&1
	fi
	echo "relance en root impossible : redemarrage, fin de la mise a jour au demarrage" >> "$LOG_RELANCE" 2>/dev/null
	sudo -n /usr/sbin/reboot 2>/dev/null || systemctl reboot 2>/dev/null || reboot
	exit 0
fi

{
# Suivi a l'ecran (20/11/2026) : etape en cours lue chaque seconde par la page de mise a jour de l'ecran
etape() { echo "$1" > /tmp/vyperos_etape 2>/dev/null; chmod 666 /tmp/vyperos_etape 2>/dev/null; echo "etape $1"; }
etape debut
# Jamais de mise a jour pendant une impression (en cours ou en pause) : refus, rien n'est touche
ETAT_IMPRESSION=$(curl -s -m 5 "http://127.0.0.1:7125/printer/objects/query?print_stats=state" 2>/dev/null)
if echo "$ETAT_IMPRESSION" | grep -qE '"state": *"(printing|paused)"'; then
	echo "Mise a jour refusee : impression en cours. Relancez la mise a jour une fois l'impression terminee."
	etape refus
	exit 1
fi
if [ "$(id -u)" = "0" ]; then
    export HOME=/root
fi
export GIT_CONFIG_GLOBAL="${HOME}/.gitconfig"
git config --global --replace-all safe.directory '*'
git config --global pull.rebase false

# Depots VOLUMIC prives (.volumic, KlipperScreen) : git lance par l'utilisateur Volumic, seul a avoir
# les cles de deploiement (/home/Volumic/.ssh) ; fichiers du depot rendus a Volumic avant
git_volumic() {
	chown -R Volumic:Volumic "$PWD" 2>/dev/null
	runuser -u Volumic -- env HOME=/home/Volumic GIT_CONFIG_GLOBAL=/home/Volumic/.gitconfig git "$@"
}
runuser -u Volumic -- env HOME=/home/Volumic git config --global pull.rebase false

ping -q -c 2 -W 3 8.8.8.8 >/dev/null 2>&1	# test if internet is connected
if [ $? -eq 0 ]; then	# internet connected
	# VOLUMIC (02/12/2026) : depots abimes par une coupure pendant une mise a jour precedente -> repares
	REP=/home/Volumic/VyperOS/git_reparer.sh; [ -f "$REP" ] || REP=/home/Volumic/printer_data/config/.volumic/system/git_reparer.sh
	for DEPOT in /home/Volumic/printer_data/config/.volumic /home/Volumic/KlipperScreen /home/Volumic/klipper /home/Volumic/moonraker /home/Volumic/moonraker-obico; do bash "$REP" "$DEPOT"; done

	# Force system update after boot
	cd /home/Volumic/VyperOS
	if [ -d "sys1" ]; then
		rmdir sys1
	fi

	echo "Internet update"
	systemctl stop klipper

	etape configurations
	# Update configurations
	cd /home/Volumic/printer_data/config/.volumic
	git_volumic reset --hard
	git_volumic clean -fd
	git_volumic pull
	cp -f /home/Volumic/printer_data/config/.volumic/system/*.sh /home/Volumic/VyperOS
	# Fichiers systeme, migrations et paquets : appliques au redemarrage par system_update.sh (sys1 retire)
	sudo chmod 776 /home/Volumic/VyperOS/updater/*.sh
	sudo chmod 776 /home/Volumic/VyperOS/*.sh
	cp -u -f /home/Volumic/printer_data/config/.volumic/updater/*.* /home/Volumic/VyperOS/updater
	HKS=/home/Volumic/VyperOS/ksconf_merge.sh; [ -f "$HKS" ] || HKS=/home/Volumic/printer_data/config/.volumic/system/ksconf_merge.sh; bash "$HKS"  # KlipperScreen.conf : menus du depot + reglages client conserves
	cd /home/Volumic
	if [ -d "Moonraker-loader" ]; then
		mv /home/Volumic/Moonraker-loader /home/Volumic/Moonraker-loader.old
	fi

	etape ecran
	# Update KlipperScreen
	cd /home/Volumic/KlipperScreen
	git_volumic reset --hard
	git_volumic clean -fd
	git_volumic pull
	bash /home/Volumic/printer_data/config/.volumic/system/deps_python.sh KlipperScreen

	etape interface_web
	# Update mainsail : telechargement et controle avant remplacement (ancienne version gardee si echec)
	bash /home/Volumic/printer_data/config/.volumic/system/mainsail_maj.sh

	etape pilotage
	# Update klipper
	cd /home/Volumic/klipper
	git_volumic reset --hard
	git_volumic clean -fd
	git_volumic pull
	bash /home/Volumic/printer_data/config/.volumic/system/deps_python.sh klipper

	etape communication
	# Update Moonraker
	cd /home/Volumic/moonraker
	git_volumic reset --hard
	git_volumic clean -fd
	git_volumic pull
	bash /home/Volumic/printer_data/config/.volumic/system/deps_python.sh moonraker
	# Timelapse : le composant est un lien vers ~/moonraker-timelapse, supprime par le git clean ci-dessus -> recree
	if [ -f /home/Volumic/moonraker-timelapse/component/timelapse.py ]; then
		ln -sfn /home/Volumic/moonraker-timelapse/component/timelapse.py /home/Volumic/moonraker/moonraker/components/timelapse.py
		chown -h Volumic:Volumic /home/Volumic/moonraker/moonraker/components/timelapse.py
	fi

	etape obico
	# Update Obico (si installe) : code, dependances Python, fichiers rendus a Volumic (le script tourne en root)
	if [ -d "/home/Volumic/moonraker-obico/.git" ]; then
		cd /home/Volumic/moonraker-obico/
		git reset --hard
		git clean -fd
		git pull
		if [ -x /home/Volumic/moonraker-obico-env/bin/pip ] && [ -f requirements.txt ]; then
			/home/Volumic/moonraker-obico-env/bin/pip install -q -r requirements.txt
		fi
		chown -R Volumic:Volumic /home/Volumic/moonraker-obico /home/Volumic/moonraker-obico-env 2>/dev/null || true
	fi

	cd /home/Volumic/VyperOS/
	if [ -d "SAM3X8E" ]; then
		cd /home/Volumic/klipper
		etape carte_compilation
		# Update MCU
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic
		etape carte_flash
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic flash FLASH_DEVICE=/dev/serial/by-path/platform-fd840000.usb-usb-0:1:1.0
	elif [ -d "STM32H723M8" ]; then
		cd /home/Volumic/klipper
		etape accelerometre
		# Update accelerometer MCU
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		# Manta (proto EXO42Perf) : accelerometre RP2040 cherche par son identifiant USB (chemin selon le hub)
		ACC_DEV=$(ls /dev/serial/by-id/usb-Klipper_rp2040_* 2>/dev/null | head -1)
		[ -n "$ACC_DEV" ] && sudo make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc flash FLASH_DEVICE="$ACC_DEV"
		etape carte_compilation
		# Update MCU
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta
		# Carte cherchee par son identifiant USB (repli : port de la CB2 sur la Manta)
		M8_DEV=$(ls /dev/serial/by-id/usb-Klipper_stm32h723xx_* 2>/dev/null | head -1)
		[ -n "$M8_DEV" ] || M8_DEV=/dev/serial/by-path/platform-xhci-hcd.4.auto-usb-0:1.4:1.0
		etape carte_flash
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta flash FLASH_DEVICE="$M8_DEV"
	elif [ -d "STM32F103" ]; then
		cd /home/Volumic/klipper
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103
		# config completee avec les options des nouvelles versions de Klipper (sinon erreur d'edition de liens)
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103 olddefconfig
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103
		etape carte_flash
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103 flash FLASH_DEVICE=/dev/serial/by-path/platform-5101400.usb-usb-0:1:1.0
		etape carte_flash
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103 flash FLASH_DEVICE=/dev/serial/by-path/platform-5200400.usb-usb-0:1:1.0
	else
		etape bootloader
		# Bootloader Hyperlumic v2 (une seule fois, image verifiee, ecriture relue, reprises auto) : bootloader_hyperlumic.sh
		bash /home/Volumic/printer_data/config/.volumic/system/bootloader_hyperlumic.sh
		BLRC=$?
		[ "$BLRC" = "3" ] && touch /tmp/vyperos_bootloader_failed
		etape accelerometre
		# Update accelerometer MCU
		cd /home/Volumic/klipper
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		sudo make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc flash FLASH_DEVICE=/dev/serial/by-path/platform-xhci-hcd.4.auto-usb-0:1:1.0
		etape carte_compilation
		# Update MCU
		cd /home/Volumic/klipper
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic
		# Flash par la copie VyperOS (repli sur la copie du depot, lancee par bash : pas besoin du droit d'execution)
		HFS=/home/Volumic/VyperOS/hidflash_safe.sh; [ -f "$HFS" ] || HFS=/home/Volumic/printer_data/config/.volumic/system/hidflash_safe.sh
		# Pas de flash de Klipper si l'ecriture du bootloader a echoue (carte restee en mode DFU)
		etape carte_flash
		[ "$BLRC" = "3" ] || bash "$HFS" /home/Volumic/klipper/out/klipper.bin serial/by-path/platform-fd840000.usb-usb-0:1:1.0
		# make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic flash FLASH_DEVICE=/dev/serial/by-path/platform-fd840000.usb-usb-0:1:1.0
	fi

else	# no internet connexion

	echo "Local update"
	systemctl stop klipper

	cd /home/Volumic/VyperOS/
	if [ -d "SAM3X8E" ]; then
		cd /home/Volumic/klipper
		etape carte_compilation
		# Update MCU
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic
		etape carte_flash
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic flash FLASH_DEVICE=/dev/serial/by-path/platform-fd840000.usb-usb-0:1:1.0
	elif [ -d "STM32H723M8" ]; then
		etape accelerometre
		# Update accelerometer MCU
		cd /home/Volumic/klipper
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		# Manta (proto EXO42Perf) : accelerometre RP2040 cherche par son identifiant USB (chemin selon le hub)
		ACC_DEV=$(ls /dev/serial/by-id/usb-Klipper_rp2040_* 2>/dev/null | head -1)
		[ -n "$ACC_DEV" ] && sudo make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc flash FLASH_DEVICE="$ACC_DEV"
		etape carte_compilation
		# Update MCU
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta
		# Carte cherchee par son identifiant USB (repli : port de la CB2 sur la Manta)
		M8_DEV=$(ls /dev/serial/by-id/usb-Klipper_stm32h723xx_* 2>/dev/null | head -1)
		[ -n "$M8_DEV" ] || M8_DEV=/dev/serial/by-path/platform-xhci-hcd.4.auto-usb-0:1.4:1.0
		etape carte_flash
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta flash FLASH_DEVICE="$M8_DEV"
	else
		etape bootloader
		# Bootloader Hyperlumic v2 (une seule fois, image verifiee, ecriture relue, reprises auto) : bootloader_hyperlumic.sh
		bash /home/Volumic/printer_data/config/.volumic/system/bootloader_hyperlumic.sh
		BLRC=$?
		[ "$BLRC" = "3" ] && touch /tmp/vyperos_bootloader_failed
		etape accelerometre
		# Update accelerometer MCU
		cd /home/Volumic/klipper
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
		sudo make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc flash FLASH_DEVICE=/dev/serial/by-path/platform-xhci-hcd.4.auto-usb-0:1:1.0
		etape carte_compilation
		# Update MCU
		make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic
		make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic
		# Flash par la copie VyperOS (repli sur la copie du depot, lancee par bash : pas besoin du droit d'execution)
		HFS=/home/Volumic/VyperOS/hidflash_safe.sh; [ -f "$HFS" ] || HFS=/home/Volumic/printer_data/config/.volumic/system/hidflash_safe.sh
		# Pas de flash de Klipper si l'ecriture du bootloader a echoue (carte restee en mode DFU)
		etape carte_flash
		[ "$BLRC" = "3" ] || bash "$HFS" /home/Volumic/klipper/out/klipper.bin serial/by-path/platform-fd840000.usb-usb-0:1:1.0
	fi

fi

etape finalisation
# Update Mainsail images
cp -f /home/Volumic/printer_data/config/.volumic/system/img/icons/*.* /home/Volumic/mainsail/img/icons/
cp -f /home/Volumic/printer_data/config/.volumic/system/img/themes/*.* /home/Volumic/mainsail/img/themes/
cp -f /home/Volumic/printer_data/config/.volumic/system/img/*.* /home/Volumic/mainsail/img/
HKS=/home/Volumic/VyperOS/ksconf_merge.sh; [ -f "$HKS" ] || HKS=/home/Volumic/printer_data/config/.volumic/system/ksconf_merge.sh; bash "$HKS"  # KlipperScreen.conf : menus du depot + reglages client conserves
cp -f /home/Volumic/printer_data/config/.volumic/system/mainsail_style.css /home/Volumic/printer_data/config/.theme/custom.css

# Correctif DOOR_DETECT : retire le "gcode:" vide sous variable_dooractive dans printer.cfg (anciens modeles EXO42 P / IDRE)
python3 - /home/Volumic/printer_data/config/printer.cfg <<'PYEOF' || true
import re, sys
p = sys.argv[1]
try:
    s = open(p, encoding='utf-8', newline='').read()
except OSError:
    sys.exit(0)
t = re.sub(r'(\[gcode_macro DOOR_DETECT\][ \t]*\r?\nvariable_dooractive:[^\r\n]*\r?\n)gcode:[ \t]*\r?\n(?![ \t]+\S)', r'\1', s)
if t != s:
    import os
    os.makedirs('/home/Volumic/VyperOS/sauvegardes', exist_ok=True)
    open('/home/Volumic/VyperOS/sauvegardes/printer.cfg.bak_door', 'w', encoding='utf-8', newline='').write(s)
    open(p, 'w', encoding='utf-8', newline='').write(t)
    print("printer.cfg : DOOR_DETECT corrige")
PYEOF

# Auto-reparation des totaux d'historique NULL (base livree en mars 2025) : sinon Moonraker plante a chaque fin d'impression
if curl -s -f -m 10 "http://127.0.0.1:7125/server/history/totals" | python3 -c 'import sys, json; t = json.load(sys.stdin)["result"]["job_totals"]; sys.exit(0 if any(v is None for v in t.values()) else 1)' 2>/dev/null; then
	curl -s -f -m 30 -X POST "http://127.0.0.1:7125/server/history/reset_totals" >/dev/null 2>&1 && echo "Historique : totaux NULL reinitialises"
fi

cd /home/Volumic/VyperOS
cp -f /home/Volumic/printer_data/config/.volumic/system/*.sh /home/Volumic/VyperOS
sudo chmod 776 /home/Volumic/VyperOS/updater/*.sh
sudo chmod 776 /home/Volumic/VyperOS/*.sh

# Message plein ecran (console tty3 si openvt existe, sinon console tty1)
msg_ecran() {
	sudo plymouth quit 2>/dev/null || true
	printf "%b" "$1" > /tmp/vyperos_msg.txt
	if command -v openvt >/dev/null 2>&1; then
		sudo openvt -c 3 -s -f -- bash -c 'printf "\033[2J\033[H" > /dev/tty3; cat /tmp/vyperos_msg.txt > /dev/tty3'
	else
		{ printf "\033[2J\033[H"; cat /tmp/vyperos_msg.txt; } > /dev/tty1 2>/dev/null
	fi
}

# Compilations faites en root : dossier klipper rendu a Volumic (mises a jour Moonraker)
chown -R Volumic:Volumic /home/Volumic/klipper 2>/dev/null

# VOLUMIC MODIF (09/12/2026) : ecran de demarrage VyperOS installe avant le redemarrage, pour que le
# logo VOLUMIC et l'animation (avec la ligne de messages de la mise a jour du systeme) soient
# visibles des le premier demarrage qui suit
python3 /home/Volumic/printer_data/config/.volumic/system/splash/vyperos_splash.py install >> /home/Volumic/VyperOS/splash.log 2>&1 || true

# Fin de mise a jour selon la carte :
#  - Hyperlumic avec l'ancien bootloader (v1, pas de repere BL3) : la carte ne redemarre pas
#    seule, la machine doit etre eteinte electriquement
#  - Hyperlumic dont l'ecriture du bootloader v2 n'a pas abouti : redemarrage (reprise au demarrage)
#  - toutes les autres (Ultralumic, STM32F103, M8/OCTO, Hyperlumic bootloader v2) : redemarrage normal
HYPERLUMIC=1
for m in SAM3X8E STM32H723M8 STM32F103; do
	[ -d "$m" ] && HYPERLUMIC=0
done
sudo systemctl stop klipper 2>/dev/null || true
sudo systemctl stop moonraker 2>/dev/null || true
sudo systemctl stop KlipperScreen 2>/dev/null || true

if [ $HYPERLUMIC -eq 1 ] && [ -f /tmp/vyperos_bootloader_failed ]; then
	# Bootloader pas encore ecrit : la carte reste alimentee (donc en mode DFU) pendant
	# le redemarrage, et system.sh relance l'ecriture au demarrage (bootloader_hyperlumic.sh resume)
	msg_ecran "\n   FINALISATION DE LA MISE A JOUR\n   ------------------------------\n\n   La machine va redemarrer automatiquement pour terminer\n   la mise a jour de la carte electronique.\n\n"
	sync
	sleep 5
	reboot
elif [ $HYPERLUMIC -eq 1 ] && [ ! -d "BL3" ]; then
	# Ancien bootloader : extinction electrique necessaire (ecran de demarrage VyperOS sans animation,
	# sinon message en console)
	/usr/local/bin/vyperos-splash ecran-fin maj_eteindre 2>/dev/null || msg_ecran "\n\n\n\n   MISES A JOUR INSTALLEE\n   ----------------------\n\n   Veuillez eteindre la machine electriquement\n   puis rallumez-la pour finaliser la configuration...\n\n\n\n   Après redémarrage, si toutes les mise à jour ne se sont pas installé,\n   relancez une deuxième fois la mise à jour complète si necessaire.\n\n"
	while true; do
		sync
		sleep 5
	done
else
	# Redemarrage normal (« Mise a jour terminee - redemarrage... » sur l'ecran d'arret)
	/usr/local/bin/vyperos-splash au-redemarrage maj_redemarrage 2>/dev/null
	sync
	sleep 2
	reboot
fi

}
