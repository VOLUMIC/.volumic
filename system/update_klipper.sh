#!/bin/bash
{
# Jamais de mise a jour pendant une impression (en cours ou en pause) : refus, rien n'est touche
ETAT_IMPRESSION=$(curl -s -m 5 "http://127.0.0.1:7125/printer/objects/query?print_stats=state" 2>/dev/null)
if echo "$ETAT_IMPRESSION" | grep -qE '"state": *"(printing|paused)"'; then
	echo "Mise a jour refusee : impression en cours. Relancez la mise a jour une fois l'impression terminee."
	exit 1
fi
if [ "$(id -u)" = "0" ]; then
    export HOME=/root
fi
export GIT_CONFIG_GLOBAL="${HOME}/.gitconfig"
git config --global --replace-all safe.directory '*'
git config --global pull.rebase false

# git lance par l'utilisateur Volumic (le script tourne en root, lance par l'ecran avec sudo) :
# fichiers du depot toujours a Volumic (sinon Moonraker ne peut plus mettre a jour)
git_volumic() {
	chown -R Volumic:Volumic "$PWD" 2>/dev/null
	if [ "$(id -u)" = "0" ]; then
		runuser -u Volumic -- env HOME=/home/Volumic GIT_CONFIG_GLOBAL=/home/Volumic/.gitconfig git "$@"
	else
		git "$@"
	fi
}

sudo systemctl stop klipper 2>/dev/null || true
sudo systemctl stop moonraker 2>/dev/null || true
sudo systemctl stop KlipperScreen 2>/dev/null || true
sudo plymouth quit 2>/dev/null || true
sleep 2
sudo openvt -c 3 -s -f -- bash -c '
	echo "" > /dev/tty3
	echo "" > /dev/tty3
	printf "\033[2J\033[H" > /dev/tty3
	echo "" > /dev/tty3
	echo " " > /dev/tty3
	echo " " > /dev/tty3
	echo " " > /dev/tty3
	echo " " > /dev/tty3
	echo "   MISE A JOUR EN COURS, PATIENTEZ..." > /dev/tty3
	echo "   ----------------------------------" > /dev/tty3
'
ping -q -c 2 -W 3 8.8.8.8 >/dev/null 2>&1	# test if internet is connected
if [ $? -eq 0 ]; then	# internet connected
	# VOLUMIC (02/12/2026) : depots abimes par une coupure pendant une mise a jour precedente -> repares
	REP=/home/Volumic/VyperOS/git_reparer.sh; [ -f "$REP" ] || REP=/home/Volumic/printer_data/config/.volumic/system/git_reparer.sh
	for DEPOT in /home/Volumic/klipper; do bash "$REP" "$DEPOT"; done

	sudo openvt -c 3 -s -f -- bash -c 'echo " -> Core update" > /dev/tty3'
	# Update klipper
	cd /home/Volumic/klipper
	git_volumic pull
	bash /home/Volumic/printer_data/config/.volumic/system/deps_python.sh klipper

fi

# Update MCU
cd /home/Volumic/VyperOS/
if [ -d "SAM3X8E" ]; then
	cd /home/Volumic/klipper
	make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.ultralumic flash FLASH_DEVICE=/dev/serial/by-path/platform-fd840000.usb-usb-0:1:1.0
elif [ -d "STM32H723M8" ]; then
	# Update accelerometer MCU
	cd /home/Volumic/klipper
	make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
	# Manta (proto EXO42Perf) : accelerometre RP2040 cherche par son identifiant USB (chemin selon le hub)
	ACC_DEV=$(ls /dev/serial/by-id/usb-Klipper_rp2040_* 2>/dev/null | head -1)
	[ -n "$ACC_DEV" ] && sudo make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc flash FLASH_DEVICE="$ACC_DEV"
	# Update MCU
	make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta
	# Carte cherchee par son identifiant USB (repli : port de la CB2 sur la Manta)
	M8_DEV=$(ls /dev/serial/by-id/usb-Klipper_stm32h723xx_* 2>/dev/null | head -1)
	[ -n "$M8_DEV" ] || M8_DEV=/dev/serial/by-path/platform-xhci-hcd.4.auto-usb-0:1.4:1.0
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.manta flash FLASH_DEVICE="$M8_DEV"
elif [ -d "STM32F103" ]; then
	# SV08 (STM32F103) : carte mere et tete, meme firmware
	sudo openvt -c 3 -s -f -- bash -c 'echo " -> MCU update" > /dev/tty3'
	cd /home/Volumic/klipper
	make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103
	# config completee avec les options des nouvelles versions de Klipper (sinon erreur d'edition de liens)
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103 olddefconfig
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103
	sudo openvt -c 3 -s -f -- bash -c 'echo " -> Firmware flash" > /dev/tty3'
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103 flash FLASH_DEVICE=/dev/serial/by-path/platform-5101400.usb-usb-0:1:1.0
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.f103 flash FLASH_DEVICE=/dev/serial/by-path/platform-5200400.usb-usb-0:1:1.0
else
	# Update accelerometer MCU
	sudo openvt -c 3 -s -f -- bash -c 'echo " -> Accelerometer update" > /dev/tty3'
	cd /home/Volumic/klipper
	make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc
	sudo openvt -c 3 -s -f -- bash -c 'echo " -> Firmware flash" > /dev/tty3'
	sudo make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.acc flash FLASH_DEVICE=/dev/serial/by-path/platform-xhci-hcd.4.auto-usb-0:1:1.0
	# Update MCU
	sudo openvt -c 3 -s -f -- bash -c 'echo " -> MCU update" > /dev/tty3'
	make clean KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic
	make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic
	sudo openvt -c 3 -s -f -- bash -c 'echo " -> Firmware flash" > /dev/tty3'
	# Flash par la copie VyperOS (repli sur la copie du depot, lancee par bash : pas besoin du droit d'execution)
	HFS=/home/Volumic/VyperOS/hidflash_safe.sh; [ -f "$HFS" ] || HFS=/home/Volumic/printer_data/config/.volumic/system/hidflash_safe.sh
	bash "$HFS" /home/Volumic/klipper/out/klipper.bin serial/by-path/platform-fd840000.usb-usb-0:1:1.0
	# make KCONFIG_CONFIG=/home/Volumic/VyperOS/updater/config.hyperlumic flash FLASH_DEVICE=/dev/serial/by-path/platform-fd840000.usb-usb-0:1:1.0
	sudo openvt -c 3 -s -f -- bash -c 'echo " -> Finished !" > /dev/tty3'
fi

# Compilation faite en root : dossier klipper rendu a Volumic
chown -R Volumic:Volumic /home/Volumic/klipper 2>/dev/null

# Fin selon la carte (comme vyperos_update.sh) : redemarrage normal, sauf Hyperlumic avec
# l'ancien bootloader (v1, pas de repere BL3) qui doit etre eteinte electriquement
cd /home/Volumic/VyperOS
HYPERLUMIC=1
for m in SAM3X8E STM32H723M8 STM32F103; do
	[ -d "$m" ] && HYPERLUMIC=0
done
if [ $HYPERLUMIC -eq 0 ] || [ -d "BL3" ]; then
	sync
	sleep 2
	reboot
else
	sudo systemctl stop KlipperScreen 2>/dev/null || true
	sudo systemctl stop klipper 2>/dev/null || true
	sudo systemctl stop moonraker 2>/dev/null || true
	sudo plymouth quit 2>/dev/null || true
	sudo openvt -c 3 -s -f -- bash -c '
		echo "" > /dev/tty3
		echo "" > /dev/tty3
		printf "\033[2J\033[H" > /dev/tty3
		echo "" > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo "   MISES A JOUR INSTALLEE" > /dev/tty3
		echo "   ----------------------" > /dev/tty3
		echo " " > /dev/tty3
		echo "   Veuillez eteindre la machine electriquement" > /dev/tty3
		echo "   puis rallumez-la pour finaliser la configuration..." > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo " " > /dev/tty3
		echo "   Après redémarrage, si toutes les mise à jour ne se sont pas installé," > /dev/tty3
		echo "   relancez une deuxième fois la mise à jour complète si necessaire." > /dev/tty3
		echo "" > /dev/tty3
	'
	while true; do
		sync
		sleep 5
	done
fi
}
