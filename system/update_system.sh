#!/bin/bash
# =============================================================================
# VyperOS - mise a jour du systeme (bouton "Systeme" de l'ecran de mise a jour)
# Meme traitement que le demarrage qui suit une mise a jour complete :
# fichiers systeme + migrations + paquets apt (voir system_update.sh)
# =============================================================================
{
# Jamais de mise a jour pendant une impression (en cours ou en pause) : refus, rien n'est touche
ETAT_IMPRESSION=$(curl -s -m 5 "http://127.0.0.1:7125/printer/objects/query?print_stats=state" 2>/dev/null)
if echo "$ETAT_IMPRESSION" | grep -qE '"state": *"(printing|paused)"'; then
	echo "Mise a jour refusee : impression en cours. Relancez la mise a jour une fois l'impression terminee."
	exit 1
fi
ping -q -c 2 -W 3 8.8.8.8 >/dev/null 2>&1	# test if internet is connected
if [ $? -eq 0 ]; then	# internet connected
	cp -f /home/Volumic/printer_data/config/.volumic/system/*.sh /home/Volumic/VyperOS
	chmod 755 /home/Volumic/VyperOS/*.sh
	bash /home/Volumic/printer_data/config/.volumic/system/system_update.sh
fi
}
