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
if [ "$(id -u)" = "0" ]; then
	runuser -u Volumic -- "$ENV/bin/pip" install -q -r "$REQ"
else
	"$ENV/bin/pip" install -q -r "$REQ"
fi && { echo "$SUM" > "$MARK"; chown Volumic:Volumic "$MARK" 2>/dev/null; echo "dependances $1 a jour"; }
exit 0
