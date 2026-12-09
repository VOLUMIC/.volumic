#!/bin/bash
# Migration 005 (09/11/2026) : SV08 - la camera MGS1 se declare aussi comme clavier et envoie en
# continu la touche KEY_CAMERA (~25/s) : X ne voyait jamais d'inactivite, l'ecran ne passait
# jamais en veille. Entree clavier de la camera ignoree par X (la video n'est pas concernee).
# Sans effet sur les autres machines.
CFG=/home/Volumic/printer_data/config/printer.cfg
[ -f "$CFG" ] || exit 0
grep -qE '^\[include \.volumic/model_sv08\.cfg\]' "$CFG" || exit 0
F=/etc/X11/xorg.conf.d/90-volumic-camera-mgs1.conf
[ -f "$F" ] && exit 0
mkdir -p /etc/X11/xorg.conf.d
cat > "$F" <<'CONF'
# VyperOS (SV08) : la camera MGS1 (HHW microelectronics) se declare aussi comme clavier et
# envoie en continu la touche KEY_CAMERA (~25/s) : l ecran ne passait jamais en veille.
# Entree ignoree par X (la video de la camera n est pas concernee).
Section "InputClass"
    Identifier "volumic ignore clavier camera MGS1"
    MatchProduct "MGS1"
    MatchIsKeyboard "on"
    Option "Ignore" "on"
EndSection
CONF
