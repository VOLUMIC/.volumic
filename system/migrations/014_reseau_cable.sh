#!/bin/bash
# Migration 014 : priorite au cable Ethernet sur le Wi-Fi (service vyperos-reseau-cable,
# fichier installe par system_files.list).
[ -f /etc/systemd/system/vyperos-reseau-cable.service ] || exit 1
systemctl daemon-reload
systemctl enable --now vyperos-reseau-cable.service >/dev/null 2>&1
exit 0
