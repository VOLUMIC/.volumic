#!/bin/bash
# Migration 015 : groupes de macros Mainsail (accent "Étalonnage", macros manquantes ajoutees
# en fin de groupe). Moonraker n'est pas encore pret au demarrage : le script tourne a part
# et attend Moonraker (voir mainsail_groupes.py).
systemd-run --no-block --collect -p User=Volumic /usr/bin/python3 /home/Volumic/printer_data/config/.volumic/system/mainsail_groupes.py
exit 0
