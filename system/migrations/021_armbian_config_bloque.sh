#!/bin/bash
# Migration 021 : armbian-config bloque a sa version installee (Debian 11 / bullseye seulement).
# Le 07/12/2026, Armbian a publie pour bullseye une version de developpement (26.8.0-trunk) qui
# demande de nouveaux paquets : la mise a jour du systeme la laisse de cote et la page Mise a jour
# reste « pas a jour ». VyperOS n'utilise pas armbian-config : on le garde tel quel.
# Retour arriere : apt-mark unhold armbian-config
[ "$(cut -d. -f1 /etc/debian_version 2>/dev/null)" = "11" ] || exit 0
dpkg -s armbian-config >/dev/null 2>&1 || exit 0
apt-mark showhold 2>/dev/null | grep -qx armbian-config && exit 0
apt-mark hold armbian-config >/dev/null || exit 1
echo "armbian-config bloque a sa version installee ($(dpkg-query -W -f='${Version}' armbian-config))"
exit 0
