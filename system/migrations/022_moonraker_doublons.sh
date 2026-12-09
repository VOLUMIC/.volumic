#!/bin/bash
# Migration : options en double dans moonraker.conf (09/12/2026). Avant la correction de la
# migration 018, une machine dont moonraker.conf ecrivait « primary_branch = x » (images de
# septembre) recevait une 2e ligne « primary_branch: x » : Moonraker refusait alors de demarrer
# (« Duplicate option »). Garde la premiere valeur de chaque option dans chaque section, sauvegarde
# dans ~/VyperOS/sauvegardes et relance Moonraker si quelque chose a change.
CONF=/home/Volumic/printer_data/config/moonraker.conf
[ -f "$CONF" ] || exit 0
python3 - "$CONF" <<'PYMIG' || exit 1
import os, re, shutil, sys
conf = sys.argv[1]
lignes = open(conf, encoding="utf-8").read().split("\n")
out, vu, section, retire = [], set(), None, []
for l in lignes:
    m = re.match(r"\s*\[([^\]]+)\]", l)
    if m:
        section, vu = m.group(1).strip(), set()
    else:
        o = re.match(r"([A-Za-z0-9_]+)\s*[:=]", l)   # option en debut de ligne (pas une suite de valeur)
        if o and section is not None:
            if o.group(1) in vu:
                retire.append("[%s] %s" % (section, l.strip()))
                continue
            vu.add(o.group(1))
    out.append(l)
if retire:
    d = "/home/Volumic/VyperOS/sauvegardes"
    os.makedirs(d, exist_ok=True)
    shutil.copy2(conf, os.path.join(d, "moonraker.conf.avant_doublons"))
    open(conf, "w", encoding="utf-8").write("\n".join(out))
    print("moonraker.conf : doublons retires : " + " ; ".join(retire))
    open("/tmp/vyperos_moonraker_doublons", "w").close()
PYMIG
chown Volumic:Volumic "$CONF" 2>/dev/null
chown -R Volumic:Volumic /home/Volumic/VyperOS/sauvegardes 2>/dev/null
if [ -f /tmp/vyperos_moonraker_doublons ]; then
	rm -f /tmp/vyperos_moonraker_doublons
	systemctl restart moonraker 2>/dev/null
fi
exit 0
