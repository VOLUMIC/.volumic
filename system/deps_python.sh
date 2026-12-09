#!/bin/bash
# =============================================================================
# VyperOS - dependances Python d'un logiciel apres sa mise a jour (git pull)
#   deps_python.sh klipper|moonraker|KlipperScreen
# Installees dans l'environnement du logiciel, par l'utilisateur Volumic, seulement si
# le fichier des dependances a change depuis la derniere installation (empreinte gardee
# dans ~/VyperOS/.deps_<logiciel>).
# =============================================================================
H=/home/Volumic
case "$1" in
	klipper)       ENV="$H/klippy-env";          REQ="$H/klipper/scripts/klippy-requirements.txt" ;;
	moonraker)     ENV="$H/moonraker-env";       REQ="$H/moonraker/scripts/moonraker-requirements.txt" ;;
	KlipperScreen) ENV="$H/.KlipperScreen-env";  REQ="$H/KlipperScreen/scripts/KlipperScreen-requirements.txt" ;;
	*) echo "usage : $0 klipper|moonraker|KlipperScreen" >&2; exit 2 ;;
esac
[ -x "$ENV/bin/pip" ] && [ -f "$REQ" ] || exit 0
MARK="$H/VyperOS/.deps_$1"
SUM=$(md5sum "$REQ" | cut -d' ' -f1)
[ "$(cat "$MARK" 2>/dev/null)" = "$SUM" ] && exit 0
# VOLUMIC MODIF (09/12/2026) : verification rapide avant pip (quelques secondes au lieu de plusieurs
# minutes) : si tout ce que demande le fichier est deja installe dans l'environnement, rien a faire
VERIF='import sys, pkg_resources
reqs = []
for l in open(sys.argv[1]):
    l = l.split("#")[0].strip()
    if not l:
        continue
    if l.split("=")[0].split()[0] in ("--find-links", "-f", "--prefer-binary", "--only-binary", "--extra-index-url", "--index-url", "-i"):
        continue
    if l.startswith("-") or "://" in l or "@" in l:
        sys.exit(1)
    reqs.append(l)
pkg_resources.require(reqs)'
if [ "$(id -u)" = "0" ]; then
	runuser -u Volumic -- "$ENV/bin/python" -c "$VERIF" "$REQ" >/dev/null 2>&1; OK=$?
else
	"$ENV/bin/python" -c "$VERIF" "$REQ" >/dev/null 2>&1; OK=$?
fi
if [ $OK -eq 0 ]; then
	echo "$SUM" > "$MARK"; chown Volumic:Volumic "$MARK" 2>/dev/null
	echo "dependances $1 deja presentes"
	exit 0
fi
if [ "$(id -u)" = "0" ]; then
	runuser -u Volumic -- "$ENV/bin/pip" install -q -r "$REQ"
else
	"$ENV/bin/pip" install -q -r "$REQ"
fi && { echo "$SUM" > "$MARK"; chown Volumic:Volumic "$MARK" 2>/dev/null; echo "dependances $1 a jour"; }
exit 0
