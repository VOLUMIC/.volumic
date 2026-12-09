#!/bin/bash
# Migration 019 : depots git de la machine dont la reference origin/HEAD pointe vers une branche
# absente du depot distant (ex. origin/main apres passage sur un depot dev / dev2). Git l'ignore
# avec un avertissement, mais le menage automatique (git gc) echoue a chaque fois : le depot
# grossit sans fin. On supprime la reference cassee et le compte-rendu d'echec (.git/gc.log).
for d in /home/Volumic/printer_data/config/.volumic /home/Volumic/KlipperScreen \
		/home/Volumic/klipper /home/Volumic/moonraker /home/Volumic/moonraker-obico; do
	[ -d "$d/.git" ] || continue
	if [ -e "$d/.git/refs/remotes/origin/HEAD" ] && \
			! runuser -u Volumic -- git -C "$d" rev-parse -q --verify refs/remotes/origin/HEAD >/dev/null 2>&1; then
		runuser -u Volumic -- git -C "$d" remote set-head origin -d >/dev/null 2>&1 || rm -f "$d/.git/refs/remotes/origin/HEAD"
		echo "$d : reference origin/HEAD cassee supprimee"
	fi
	rm -f "$d/.git/gc.log"
done
exit 0
