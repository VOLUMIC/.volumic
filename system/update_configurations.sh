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

# Depots VOLUMIC prives (.volumic, KlipperScreen) : git lance par l'utilisateur Volumic, seul a avoir
# les cles de deploiement (/home/Volumic/.ssh) ; en root (lance par l'ecran avec sudo), git ne
# trouvait pas l'alias github-volumic-dev / github-ks-dev et la mise a jour ne faisait rien
git_volumic() {
	chown -R Volumic:Volumic "$PWD" 2>/dev/null
	if [ "$(id -u)" = "0" ]; then
		runuser -u Volumic -- env HOME=/home/Volumic GIT_CONFIG_GLOBAL=/home/Volumic/.gitconfig git "$@"
	else
		git "$@"
	fi
}

ping -q -c 2 -W 3 8.8.8.8 >/dev/null 2>&1	# test if internet is connected
if [ $? -eq 0 ]; then	# internet connected
	# VOLUMIC (02/12/2026) : depots abimes par une coupure pendant une mise a jour precedente -> repares
	REP=/home/Volumic/VyperOS/git_reparer.sh; [ -f "$REP" ] || REP=/home/Volumic/printer_data/config/.volumic/system/git_reparer.sh
	for DEPOT in /home/Volumic/printer_data/config/.volumic; do bash "$REP" "$DEPOT"; done

	sudo service klipper stop

	# Update configurations
	cd /home/Volumic/printer_data/config/.volumic
	git_volumic reset --hard
	git_volumic clean -fd
	git_volumic pull
	cp -u -f /home/Volumic/printer_data/config/.volumic/updater/*.* /home/Volumic/VyperOS/updater
	sudo chmod 776 /home/Volumic/VyperOS/updater/*.sh
	HKS=/home/Volumic/VyperOS/ksconf_merge.sh; [ -f "$HKS" ] || HKS=/home/Volumic/printer_data/config/.volumic/system/ksconf_merge.sh; bash "$HKS"  # KlipperScreen.conf : menus du depot + reglages client conserves
	cd /home/Volumic
	if [ -d "Moonraker-loader" ]; then
		mv /home/Volumic/Moonraker-loader /home/Volumic/Moonraker-loader.old
	fi

	cp -f /home/Volumic/printer_data/config/.volumic/system/*.sh /home/Volumic/VyperOS
	# Fichiers systeme et migrations (system_files.list, system/migrations/) depuis le depot a jour
	bash /home/Volumic/printer_data/config/.volumic/system/system_update.sh --files
	sudo chmod 776 /home/Volumic/VyperOS/*.sh
	sudo service klipper start
fi
}
