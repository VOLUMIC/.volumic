#!/bin/bash
# Migration 013 : connexions Wi-Fi retentees sans fin.
# Par defaut NetworkManager abandonne une connexion Wi-Fi apres 4 echecs (box ou borne
# eteinte au demarrage de la machine) et ne la relance plus : la machine restait sans Wi-Fi
# (et donc sans son IP fixe Wi-Fi) jusqu'au redemarrage suivant (SH65Perf 2 et 3, 16/11/2026).
command -v nmcli >/dev/null || exit 0
systemctl is-active -q NetworkManager || exit 1
nmcli -t -f UUID,TYPE con show | while IFS=: read -r uuid type; do
	[ "$type" = "802-11-wireless" ] || continue
	nmcli con modify "$uuid" connection.autoconnect-retries 0
done
exit 0
