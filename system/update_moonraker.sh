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

ping -q -c 2 -W 3 8.8.8.8 >/dev/null 2>&1	# test if internet is connected
if [ $? -eq 0 ]; then	# internet connected
	# VOLUMIC (02/12/2026) : depots abimes par une coupure pendant une mise a jour precedente -> repares
	REP=/home/Volumic/VyperOS/git_reparer.sh; [ -f "$REP" ] || REP=/home/Volumic/printer_data/config/.volumic/system/git_reparer.sh
	for DEPOT in /home/Volumic/moonraker; do bash "$REP" "$DEPOT"; done

	sudo service moonraker stop
	# Update Moonraker
	cd /home/Volumic/moonraker
	git_volumic pull
	bash /home/Volumic/printer_data/config/.volumic/system/deps_python.sh moonraker
	sleep 2
	sudo service moonraker start

fi
}
