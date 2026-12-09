#!/bin/bash
# =============================================================================
# VyperOS - securite des sites sensibles : couper / retablir SSH et le reseau
# Lance en root par KlipperScreen (page Systeme) : sudo bash ~/VyperOS/securite.sh <commande>
#   etat              -> "ssh=on|off reseau=on|off"
#   ssh off | on      -> SSH coupe totalement (service + socket arretes, desactives, masques,
#                        sessions ouvertes fermees) / configuration d'avant retablie
#   reseau off | on   -> toutes les cartes reseau detectees coupees (Ethernet, Wi-Fi, USB,
#                        Bluetooth) / configuration d'avant retablie
#   appliquer         -> au demarrage (service vyperos-reseau-coupe) : recoupe le reseau
#                        si la coupure est active
# Le bus CAN (can*) n'est pas une carte reseau : il n'est jamais coupe (liaison Klipper).
# L'etat d'avant coupure est garde dans /var/lib/vyperos/securite/ et survit au redemarrage.
# =============================================================================
{
ETAT=/var/lib/vyperos/securite
UNIT=/etc/systemd/system/vyperos-reseau-coupe.service
SELF=/home/Volumic/printer_data/config/.volumic/system/securite.sh
mkdir -p "$ETAT" && chmod 700 "$ETAT"

# Cartes reseau physiques (pas lo, pas les bus CAN)
cartes() {
	local i n
	for i in /sys/class/net/*; do
		n=$(basename "$i")
		[ "$n" = "lo" ] && continue
		[ -e "$i/device" ] || continue
		[ "$(cat "$i/type" 2>/dev/null)" = "280" ] && continue   # CAN
		case "$n" in can*) continue ;; esac
		echo "$n"
	done
}
ifupdown_gere() {  # interface declaree dans /etc/network/interfaces(.d)
	ifquery --list 2>/dev/null | grep -qx "$1"
}

ssh_etat() { [ -f "$ETAT/ssh.avant" ] && echo off || echo on; }
reseau_etat() { [ -f "$ETAT/reseau.avant" ] && echo off || echo on; }

ssh_off() {
	[ -f "$ETAT/ssh.avant" ] && return 0
	{
		echo "service_enabled=$(systemctl is-enabled ssh.service 2>/dev/null)"
		echo "service_active=$(systemctl is-active ssh.service 2>/dev/null)"
		echo "socket_enabled=$(systemctl is-enabled ssh.socket 2>/dev/null)"
		echo "socket_active=$(systemctl is-active ssh.socket 2>/dev/null)"
	} > "$ETAT/ssh.avant"
	systemctl disable --now ssh.socket ssh.service >/dev/null 2>&1
	systemctl mask ssh.service ssh.socket >/dev/null 2>&1
	pkill -x sshd >/dev/null 2>&1; pkill -f '^sshd:' >/dev/null 2>&1   # sessions deja ouvertes
	echo "SSH coupe"
}
ssh_on() {
	[ -f "$ETAT/ssh.avant" ] || return 0
	. "$ETAT/ssh.avant"
	systemctl unmask ssh.service ssh.socket >/dev/null 2>&1
	[ "$service_enabled" = "enabled" ] && systemctl enable ssh.service >/dev/null 2>&1
	[ "$socket_enabled" = "enabled" ] && systemctl enable ssh.socket >/dev/null 2>&1
	[ "$socket_active" = "active" ] && systemctl start ssh.socket >/dev/null 2>&1
	[ "$service_active" = "active" ] && systemctl start ssh.service >/dev/null 2>&1
	rm -f "$ETAT/ssh.avant"
	echo "SSH retabli"
}

couper_cartes() {
	local n
	nmcli networking off >/dev/null 2>&1
	nmcli radio all off >/dev/null 2>&1
	for n in $(cartes); do
		if ifupdown_gere "$n"; then ifdown --force "$n" >/dev/null 2>&1; fi
		ip link set "$n" down >/dev/null 2>&1
	done
	for r in /sys/class/rfkill/rfkill*; do [ -w "$r/soft" ] && echo 1 > "$r/soft"; done
}
reseau_off() {
	[ -f "$ETAT/reseau.avant" ] && return 0
	local n r
	{
		echo "nm_reseau=$(nmcli networking 2>/dev/null)"
		echo "nm_wifi=$(nmcli radio wifi 2>/dev/null)"
		echo "nm_wwan=$(nmcli radio wwan 2>/dev/null)"
		printf 'cartes_up="'; for n in $(cartes); do [ "$(cat /sys/class/net/$n/operstate)" != "down" ] && printf '%s ' "$n"; done; echo '"'
		printf 'rfkill_libres="'; for r in /sys/class/rfkill/rfkill*; do [ -f "$r/soft" ] && [ "$(cat "$r/soft")" = "0" ] && printf '%s ' "$(basename "$r")"; done; echo '"'
	} > "$ETAT/reseau.avant"
	couper_cartes
	# Coupure maintenue au demarrage, juste apres la mise en route du reseau
	cat > "$UNIT" <<UNITEOF
[Unit]
Description=VyperOS - reseau coupe (securite, page Systeme de l'ecran)
After=networking.service NetworkManager.service
Before=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash $SELF appliquer

[Install]
WantedBy=multi-user.target
UNITEOF
	systemctl daemon-reload; systemctl enable vyperos-reseau-coupe.service >/dev/null 2>&1
	echo "Reseau coupe"
}
reseau_on() {
	[ -f "$ETAT/reseau.avant" ] || return 0
	local n r
	. "$ETAT/reseau.avant"
	systemctl disable vyperos-reseau-coupe.service >/dev/null 2>&1
	rm -f "$UNIT"; systemctl daemon-reload
	for r in $rfkill_libres; do [ -w "/sys/class/rfkill/$r/soft" ] && echo 0 > "/sys/class/rfkill/$r/soft"; done
	for n in $cartes_up; do
		ip link set "$n" up >/dev/null 2>&1
		if ifupdown_gere "$n"; then ifup --force "$n" >/dev/null 2>&1; fi
	done
	[ "$nm_wifi" = "enabled" ] && nmcli radio wifi on >/dev/null 2>&1
	[ "$nm_wwan" = "enabled" ] && nmcli radio wwan on >/dev/null 2>&1
	[ "$nm_reseau" = "enabled" ] && nmcli networking on >/dev/null 2>&1
	rm -f "$ETAT/reseau.avant"
	echo "Reseau retabli"
}

case "$1 $2" in
	"etat "*) echo "ssh=$(ssh_etat) reseau=$(reseau_etat)" ;;
	"ssh off") ssh_off ;;
	"ssh on") ssh_on ;;
	"reseau off") reseau_off ;;
	"reseau on") reseau_on ;;
	"appliquer "*) [ -f "$ETAT/reseau.avant" ] && couper_cartes; [ -f "$ETAT/ssh.avant" ] && ssh_off; true ;;
	*) echo "usage : securite.sh etat | ssh on|off | reseau on|off | appliquer"; exit 2 ;;
esac
exit 0
}
