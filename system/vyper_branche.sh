#!/bin/bash
# =============================================================================
# VyperOS - branche des mises a jour (20/11/2026), lance par l'ecran (mode atelier) en Volumic
#   vyper_branche.sh production|beta [--essai]
#   production : depots publics (.volumic main, KlipperScreen master)
#   beta       : depots prives de developpement (dev ; dev2 sur Debian 13), cles de deploiement
#                de l'atelier obligatoires
# Change l'origine et la branche des deux depots, et moonraker.conf (update_manager) ; la mise
# a jour reste manuelle (page Mise a jour). --essai : verifications seulement, rien n'est change.
# =============================================================================
CIBLE=$1; ESSAI=$2
VOL=/home/Volumic/printer_data/config/.volumic
KSD=/home/Volumic/KlipperScreen
CONF=/home/Volumic/printer_data/config/moonraker.conf
erreur() { echo "$1"; exit 1; }

ETAT=$(curl -s -m 5 "http://127.0.0.1:7125/printer/objects/query?print_stats=state" 2>/dev/null)
echo "$ETAT" | grep -qE '"state": *"(printing|paused)"' && erreur "impression en cours : changement refusé"
CODE=$(. /etc/os-release 2>/dev/null; echo "$VERSION_CODENAME")

case "$CIBLE" in
	beta)
		grep -qs "Host github-volumic-dev" ~/.ssh/config && grep -qs "Host github-ks-dev" ~/.ssh/config \
			|| erreur "clés de déploiement absentes : réservé aux machines de l'atelier"
		B=dev; [ "$CODE" = "trixie" ] && B=dev2
		U1=git@github-volumic-dev:VOLUMIC/.volumic-dev.git; B1=$B
		U2=git@github-ks-dev:VOLUMIC/KlipperScreen-dev.git; B2=$B ;;
	production)
		[ "$CODE" = "trixie" ] && erreur "pas encore de version publiée pour Debian 13 : la machine reste en bêta"
		U1=https://github.com/VOLUMIC/.volumic.git; B1=main
		U2=https://github.com/VOLUMIC/KlipperScreen.git; B2=master ;;
	*) erreur "usage : vyper_branche.sh production|beta [--essai]" ;;
esac

# depots joignables, branches presentes
timeout 40 git ls-remote --exit-code --heads "$U1" "$B1" >/dev/null 2>&1 || erreur "dépôt $U1 ($B1) injoignable"
timeout 40 git ls-remote --exit-code --heads "$U2" "$B2" >/dev/null 2>&1 || erreur "dépôt $U2 ($B2) injoignable"
echo "actuel : $(git -C $VOL rev-parse --abbrev-ref HEAD) / $(git -C $KSD rev-parse --abbrev-ref HEAD) -> $CIBLE : $B1 / $B2"
[ "$ESSAI" = "--essai" ] && { echo "essai : rien n'est changé"; exit 0; }

bascule() {   # bascule <dossier> <origine> <branche>
	cd "$1" || erreur "dossier $1 absent"
	git remote set-url origin "$2" || erreur "origine de $1 non modifiée"
	timeout 300 git fetch -q origin "$3" || erreur "téléchargement de $3 impossible ($1)"
	git checkout -q -f -B "$3" "origin/$3" || erreur "passage sur $3 impossible ($1)"
	git branch -q --set-upstream-to="origin/$3" "$3" 2>/dev/null
}
bascule "$VOL" "$U1" "$B1"
bascule "$KSD" "$U2" "$B2"

# moonraker.conf : origine et branche des deux depots (page Mise a jour / Mainsail)
if [ -f "$CONF" ]; then
	cp -f "$CONF" "/home/Volumic/VyperOS/sauvegardes/moonraker.conf.avant_branche_$(date +%Y%m%d%H%M)" 2>/dev/null
	python3 - "$CONF" "$U1" "$B1" "$U2" "$B2" <<'PY'
import re, sys
conf, u1, b1, u2, b2 = sys.argv[1:6]
voulu = {"configurations": (u1, b1), "KlipperScreen": (u2, b2)}
out, section = [], None
for l in open(conf, encoding="utf-8").read().split("\n"):
    m = re.match(r"\s*\[([^\]]+)\]", l)
    if m:
        mots = m.group(1).split()
        section = mots[1] if len(mots) == 2 and mots[0] == "update_manager" and mots[1] in voulu else None
    elif section:
        if re.match(r"\s*origin\s*[:=]", l):
            l = "origin: %s" % voulu[section][0]
        elif re.match(r"\s*primary_branch\s*[:=]", l):
            l = "primary_branch: %s" % voulu[section][1]
    out.append(l)
open(conf, "w", encoding="utf-8").write("\n".join(out))
PY
fi
cp -f "$VOL"/system/*.sh /home/Volumic/VyperOS/ 2>/dev/null
echo "branche : $B1 / $B2"
exit 0
