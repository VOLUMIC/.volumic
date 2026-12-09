#!/bin/bash
# =============================================================================
# VyperOS - reparation d'un depot git abime (02/12/2026)
# Une coupure de courant pendant une mise a jour laisse des fichiers vides dans .git (objets,
# references, index, HEAD) et des verrous : git refuse ensuite toute mise a jour (« object file
# ... is empty », « reference broken »). Fichiers vides et verrous anciens supprimes, depot
# retelecharge, remis sur sa branche distante si sa version courante est illisible.
# Ne fait rien sur un depot sain. Journal : ~/VyperOS/sauvegardes/git_reparer.log
#   git_reparer.sh <dossier du depot>
# =============================================================================
D=$1
[ -d "$D/.git" ] || exit 0
VIDES=$(find "$D/.git" -type f -empty ! -path "*/hooks/*" 2>/dev/null)
VERROUS=$(find "$D/.git" -maxdepth 3 -type f -name "*.lock" -mmin +10 2>/dev/null)
[ -z "$VIDES$VERROUS" ] && exit 0

PROPRIO=$(stat -c %U "$D")
g() {
	if [ "$(id -un)" = "$PROPRIO" ]; then
		timeout 900 git -C "$D" "$@"
	else
		timeout 900 runuser -u "$PROPRIO" -- env HOME="/home/$PROPRIO" GIT_CONFIG_GLOBAL="/home/$PROPRIO/.gitconfig" git -C "$D" "$@"
	fi
}
gx() {   # git hors du depot (clone)
	if [ "$(id -un)" = "$PROPRIO" ]; then
		timeout 1800 git "$@"
	else
		timeout 1800 runuser -u "$PROPRIO" -- env HOME="/home/$PROPRIO" GIT_CONFIG_GLOBAL="/home/$PROPRIO/.gitconfig" git "$@"
	fi
}
LOG=/home/Volumic/VyperOS/sauvegardes/git_reparer.log
mkdir -p "$(dirname "$LOG")" 2>/dev/null
{ echo "=== $(date '+%F %T') $D : réparation (coupure pendant une mise à jour ?)"; echo "$VIDES"; echo "$VERROUS"; } >> "$LOG" 2>/dev/null
echo "git_reparer : $D abîmé (coupure pendant une mise à jour ?) : réparation"

# branche (lue avant de supprimer un HEAD vide)
B=$(sed -n 's#^ref: refs/heads/##p' "$D/.git/HEAD" 2>/dev/null)
printf '%s\n' "$VIDES" "$VERROUS" | while read -r f; do [ -n "$f" ] && rm -f "$f"; done
if [ ! -s "$D/.git/HEAD" ]; then
	[ -n "$B" ] || B=$(ls "$D/.git/refs/heads" 2>/dev/null | head -1)
	[ -n "$B" ] || B=$(sed -n 's#^[0-9a-f]* refs/heads/##p' "$D/.git/packed-refs" 2>/dev/null | head -1)
	[ -n "$B" ] || B=master
	echo "ref: refs/heads/$B" > "$D/.git/HEAD"
	chown "$PROPRIO:$PROPRIO" "$D/.git/HEAD" 2>/dev/null
fi
[ -n "$B" ] || B=$(g symbolic-ref --short -q HEAD)

g fetch -q origin "$B" 2>&1 | tail -3
if ! g rev-parse -q --verify "HEAD^{commit}" >/dev/null 2>&1 \
		|| ! g fsck --connectivity-only --no-dangling >/dev/null 2>&1 \
		|| [ ! -f "$D/.git/index" ]; then
	g reset -q --hard "origin/$B" && echo "git_reparer : $D remis sur origin/$B"
fi
ERR=$(g fsck --connectivity-only --no-dangling 2>&1 | grep -ci "error\|missing\|corrupt\|broken")
if [ "$ERR" != "0" ]; then
	# des objets deja connus du depot manquent (git ne les retelecharge pas) : depot retelecharge en entier
	URL=$(g remote get-url origin)
	T="$D.reparation.$$"
	rm -rf "$T"
	echo "git_reparer : $D : objets manquants, nouveau téléchargement complet du dépôt"
	if [ -n "$URL" ] && gx clone -q --branch "$B" --single-branch "$URL" "$T"; then
		rm -rf "$D/.git" && mv "$T/.git" "$D/.git" && rm -rf "$T"
		g reset -q --hard "origin/$B"
		ERR=$(g fsck --connectivity-only --no-dangling 2>&1 | grep -ci "error\|missing\|corrupt\|broken")
	else
		rm -rf "$T"
	fi
fi
echo "fin : $ERR erreur(s) restante(s)" >> "$LOG" 2>/dev/null
[ "$ERR" = "0" ] && echo "git_reparer : $D réparé" || echo "git_reparer : $D : $ERR erreur(s) restante(s)"
exit 0
