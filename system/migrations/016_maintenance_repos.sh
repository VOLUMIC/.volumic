#!/bin/bash
# Migration 016 : rien de lourd en arriere-plan pendant que la machine travaille
# - janus systeme coupe : Obico lance son propre janus, avec sa configuration
# - man-db (index des pages de manuel) : minuterie coupee, plus regenere par apt
# - mises a jour automatiques Debian coupees (apt-daily, unattended-upgrades) ; reglages
#   apt dans /etc/apt/apt.conf.d/99vyperos-maj-auto (system_files.list)
# - logrotate et fstrim : minuteries Debian (rattrapees au demarrage) remplacees par
#   vyperos-maintenance.timer, qui ne les lance que machine au repos ; e2scrub (LVM) inutile
[ -f /etc/systemd/system/vyperos-maintenance.timer ] || exit 1
[ -f /etc/apt/apt.conf.d/99vyperos-maj-auto ] || exit 1
systemctl list-unit-files --no-legend > /home/Volumic/VyperOS/unit-files.avant-016.txt 2>/dev/null
for u in janus.service man-db.timer apt-daily.timer apt-daily-upgrade.timer unattended-upgrades.service \
	logrotate.timer fstrim.timer e2scrub_all.timer; do
	systemctl list-unit-files --no-legend "$u" 2>/dev/null | grep -q . || continue
	systemctl disable --now "$u" >/dev/null 2>&1
done
command -v debconf-set-selections >/dev/null && echo "man-db man-db/auto-update boolean false" | debconf-set-selections
rm -f /var/lib/man-db/auto-update
systemctl daemon-reload
systemctl enable --now vyperos-maintenance.timer >/dev/null 2>&1 || exit 1
exit 0
