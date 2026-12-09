#!/bin/bash
# Migration 012 : nouvelle gestion des cles USB (usb_auto.sh, montage automatique en lecture
# seule dans gcodes/USB). Retire les copies d'execution des anciens scripts USB, que
# system.sh ne supprime pas (il recopie seulement les scripts du depot dans ~/VyperOS).
VY=/home/Volumic/VyperOS
for f in mountusb.sh unmountusb.sh copyusb.sh copyusb2.sh; do
	rm -f "$VY/$f"
done
# ancienne regle (jamais installee par system_files.list, mais presente sur d'anciennes images ?)
rm -f /etc/udev/rules.d/90-usb-inout.rules
# ancien point de montage de copyusb.sh, s'il est vide
mountpoint -q /home/Volumic/usb_mount 2>/dev/null || rmdir /home/Volumic/usb_mount 2>/dev/null
exit 0
