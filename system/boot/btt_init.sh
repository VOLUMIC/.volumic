#!/bin/bash
# =============================================================================
# VyperOS - demarrage (lance par /etc/rc.local)
# Installe dans /boot/scripts par system_update.sh (system_files.list) :
# ne pas modifier sur les machines, modifier .volumic/system/boot/btt_init.sh
# =============================================================================
{
printf "\033[2J\033[H\033[?25l" > /dev/tty1
echo " " > /dev/tty1
echo "  VyperOS starting..." > /dev/tty1

# Droits : les mises a jour lancees en root par les anciennes versions laissent des fichiers a root
# (Klipper, Moonraker et l'ecran, en Volumic, ne peuvent plus les modifier). Le parcours complet de
# /home/Volumic (~21 000 fichiers, ~40 s au demarrage) n'est fait que si un depot a change depuis le
# demarrage precedent (premier demarrage apres une mise a jour) ; sinon seulement ~/VyperOS et les
# deux premiers niveaux de printer_data (fichiers ecrits par les scripts root : logs, moonraker.conf...).
SIG_FICHIER=/home/Volumic/VyperOS/.signature_depots
SIG=$(for d in /home/Volumic/printer_data/config/.volumic /home/Volumic/KlipperScreen /home/Volumic/klipper \
		/home/Volumic/moonraker /home/Volumic/moonraker-obico /home/Volumic/crowsnest; do
	h=$(cat "$d/.git/HEAD" 2>/dev/null) || continue
	case "$h" in
		ref:*) r=${h#ref: }; echo "$d $r $(cat "$d/.git/$r" 2>/dev/null || grep " $r\$" "$d/.git/packed-refs" 2>/dev/null)" ;;
		*) echo "$d $h" ;;
	esac
done | md5sum | cut -d' ' -f1)
if [ "$SIG" != "$(cat "$SIG_FICHIER" 2>/dev/null)" ]; then
	find /home/Volumic \( ! -user Volumic -o ! -group Volumic \) -exec chown -h Volumic:Volumic {} + 2>/dev/null
	echo "$SIG" > "$SIG_FICHIER"
fi
find /home/Volumic/VyperOS /home/Volumic/printer_data -maxdepth 2 \( ! -user Volumic -o ! -group Volumic \) \
	-exec chown -h Volumic:Volumic {} + 2>/dev/null

cd /home/Volumic/printer_data/gcodes
if [ ! -d "SecureMemory" ]; then
  mkdir SecureMemory
  chmod -R 776 SecureMemory
  rmdir SecureMemory/lost+found --ignore-fail-on-non-empty
fi
sync

cd /boot/scripts

#./extend_fs.sh

#./genmac.sh

./system_cfg.sh &

# regular sync to prevent data loss when direct power outage
./sync.sh &

# Configuration et mises a jour systeme VyperOS (lance par bash : pas besoin du droit d'execution)
bash /home/Volumic/printer_data/config/.volumic/system/system.sh
}
