#!/bin/bash
# Migration 018 : dans moonraker.conf, primary_branch des depots VOLUMIC (configurations,
# KlipperScreen) = branche reellement utilisee par le depot sur la machine. Certaines images
# de production declaraient "primary_branch: dev" sur les depots publics alors que la machine
# est sur main / master (branches dev publiques abandonnees). Sauvegarde dans ~/VyperOS/sauvegardes.
# 09/12/2026 : les deux syntaxes « primary_branch: x » et « primary_branch = x » (images de
# septembre) sont reconnues ; avant, une 2e ligne etait ajoutee et Moonraker ne demarrait plus.
CONF=/home/Volumic/printer_data/config/moonraker.conf
[ -f "$CONF" ] || exit 0
B1=$(runuser -u Volumic -- git -C /home/Volumic/printer_data/config/.volumic rev-parse --abbrev-ref HEAD 2>/dev/null)
B2=$(runuser -u Volumic -- git -C /home/Volumic/KlipperScreen rev-parse --abbrev-ref HEAD 2>/dev/null)
python3 - "$CONF" "$B1" "$B2" <<'PYMIG'
import re, sys, os, shutil
conf, b1, b2 = sys.argv[1], sys.argv[2], sys.argv[3]
branches = {"configurations": b1, "KlipperScreen": b2}
lignes = open(conf, encoding="utf-8").read().split("\n")
out, section, debut, change = [], None, 0, False

def fermer(nom, debut):
    global change
    b = branches.get(nom)
    if not b or b == "HEAD":
        return
    if not any(re.match(r"\s*primary_branch\s*[:=]", l) for l in out[debut:]):
        k = len(out)
        while k > debut + 1 and out[k - 1].strip() == "":
            k -= 1
        out.insert(k, "primary_branch: %s" % b)
        change = True

for l in lignes:
    m = re.match(r"\s*\[([^\]]+)\]", l)
    if m:
        if section in branches:
            fermer(section, debut)
        mots = m.group(1).split()
        section = mots[1] if len(mots) == 2 and mots[0] == "update_manager" else None
        debut = len(out)
    elif section in branches:
        b = branches[section]
        mm = re.match(r"(\s*primary_branch\s*[:=]\s*)(\S+)(.*)$", l)
        if mm and b and b != "HEAD" and mm.group(2) != b:
            l = "%s%s%s" % (mm.group(1), b, mm.group(3))
            change = True
    out.append(l)
if section in branches:
    fermer(section, debut)
if change:
    d = "/home/Volumic/VyperOS/sauvegardes"
    os.makedirs(d, exist_ok=True)
    shutil.copy2(conf, os.path.join(d, "moonraker.conf.avant_018"))
    open(conf, "w", encoding="utf-8").write("\n".join(out))
    print("moonraker.conf : primary_branch aligne (configurations=%s, KlipperScreen=%s)" % (b1, b2))
PYMIG
chown Volumic:Volumic "$CONF" 2>/dev/null
chown -R Volumic:Volumic /home/Volumic/VyperOS/sauvegardes 2>/dev/null
exit 0
