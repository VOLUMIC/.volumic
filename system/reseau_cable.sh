#!/bin/bash
# =============================================================================
# VyperOS - priorite au cable (service vyperos-reseau-cable, en root)
# Cable Ethernet branche et adresse IPv4 obtenue sur eth0 -> Wi-Fi deconnecte ;
# cable debranche -> Wi-Fi reconnecte (seulement s'il avait ete coupe ici).
# La machine peut avoir la meme IP fixe sur le cable et sur le Wi-Fi : une seule carte
# est active a la fois. Les routes d'une carte sans lien (cable debranche, IP fixe ifupdown
# encore posee) sont ignorees par le noyau (ignore_routes_with_linkdown).
# Coupure du reseau par securite.sh active -> ne fait rien.
# =============================================================================
RUN=/run/vyperos-cable
COUPE="$RUN/wifi_coupe"
mkdir -p "$RUN"
log() { logger -t vyperos-reseau "$*"; }
for f in all default eth0; do
	[ -e "/proc/sys/net/ipv4/conf/$f/ignore_routes_with_linkdown" ] && echo 1 > "/proc/sys/net/ipv4/conf/$f/ignore_routes_with_linkdown"
done
cable_ok() {
	[ "$(cat /sys/class/net/eth0/carrier 2>/dev/null)" = "1" ] && ip -4 -o addr show dev eth0 scope global 2>/dev/null | grep -q inet
}
wifi_connecte() {
	nmcli -t -f DEVICE,STATE dev 2>/dev/null | grep -q '^wlan0:connected'
}
while true; do
	if [ -f /var/lib/vyperos/securite/reseau.avant ] || [ ! -e /sys/class/net/wlan0 ]; then
		sleep 10; continue
	fi
	if cable_ok; then
		if wifi_connecte; then
			nmcli dev disconnect wlan0 >/dev/null 2>&1 && touch "$COUPE" && log "cable branche : Wi-Fi deconnecte"
		fi
	elif [ -f "$COUPE" ]; then
		rm -f "$COUPE"
		nmcli dev set wlan0 autoconnect yes >/dev/null 2>&1
		nmcli dev connect wlan0 >/dev/null 2>&1
		log "cable debranche : Wi-Fi reconnecte"
	fi
	sleep 3
done
