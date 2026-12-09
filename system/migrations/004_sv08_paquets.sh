#!/bin/bash
# Migration 004 (09/11/2026) : SV08 (image Sovol, carte H616 + deux STM32F103 sous Katapult)
# - python3-serial : flash des STM32F103 par make flash (outil Katapult lance par root)
# - kbd (openvt) : messages plein ecran de fin de mise a jour
# Sans effet sur les autres machines. Hors ligne : code 1, migration relancee au demarrage suivant.
CFG=/home/Volumic/printer_data/config/printer.cfg
[ -f "$CFG" ] || exit 0
grep -qE '^\[include \.volumic/model_sv08\.cfg\]' "$CFG" || exit 0
MANQUE=""
python3 -c "import serial" 2>/dev/null || MANQUE="$MANQUE python3-serial"
command -v openvt >/dev/null 2>&1 || MANQUE="$MANQUE kbd"
[ -z "$MANQUE" ] && exit 0
apt-get update -qq >/dev/null 2>&1
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $MANQUE >/dev/null 2>&1 || exit 1
python3 -c "import serial" 2>/dev/null && command -v openvt >/dev/null 2>&1
