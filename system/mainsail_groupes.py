#!/usr/bin/env python3
# =============================================================================
# VyperOS - groupes de macros du tableau de bord Mainsail (base de donnees Moonraker)
# VOLUMIC MODIF (17/11/2026), lance une fois par la migration 015 :
#  - "Etalonnage" renomme "Étalonnage" (accent) ; les autres groupes et leur ordre
#    ne changent pas (habitudes des utilisateurs)
#  - CHANGEMENT_FILAMENT ajoute a la FIN du groupe Utilitaires (si la macro existe), visible
#    seulement pendant une impression (en cours ou en pause)
#  - ETALONNAGE_USINE et PARKING_MOUSSE (macros d'atelier) retires des groupes et caches dans
#    Mainsail : accessibles seulement depuis la liste des macros de l'ecran
# Attend que Moonraker et Klipper repondent (10 min au plus). Sans groupes Mainsail
# (machine jamais ouverte dans Mainsail) : rien a faire.
# =============================================================================
import json, time, urllib.request, urllib.parse, sys

API = "http://127.0.0.1:7125"


def get(chemin):
    with urllib.request.urlopen(API + chemin, timeout=10) as r:
        return json.loads(r.read().decode())


def post(chemin, data):
    req = urllib.request.Request(API + chemin, data=json.dumps(data).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def main():
    macros = None
    for _ in range(120):
        try:
            objets = get("/printer/objects/list")["result"]["objects"]
            macros = {o.split(" ", 1)[1] for o in objets if o.startswith("gcode_macro ")}
            break
        except Exception:
            time.sleep(5)
    if macros is None:
        print("Moonraker/Klipper injoignable")
        return 1
    try:
        valeur = get("/server/database/item?namespace=mainsail&key=macros")["result"]["value"]
    except Exception:
        print("pas de groupes Mainsail : rien a faire")
        return 0
    groupes = valeur.get("macrogroups") or {}
    modifie = False
    for g in groupes.values():
        if g.get("name") == "Etalonnage":
            g["name"] = "Étalonnage"
            modifie = True

    def ajouter(noms_groupe, macro, standby=True):
        nonlocal modifie
        if macro not in macros:
            return
        if any(m.get("name") == macro for g in groupes.values() for m in g.get("macros", [])):
            return
        for g in groupes.values():
            if g.get("name") in noms_groupe:
                pos = max([m.get("pos", 0) for m in g.get("macros", [])] or [0]) + 1
                g.setdefault("macros", []).append({"pos": pos, "name": macro, "color": "group",
                                                   "showInStandby": standby, "showInPrinting": True,
                                                   "showInPause": True})
                modifie = True
                return

    ajouter(("Utilitaires",), "CHANGEMENT_FILAMENT", standby=False)

    # Macros d'atelier : seulement dans la liste des macros de l'ecran, jamais dans Mainsail
    for macro in ("ETALONNAGE_USINE", "PARKING_MOUSSE"):
        for g in groupes.values():
            avant = len(g.get("macros", []))
            g["macros"] = [m for m in g.get("macros", []) if m.get("name") != macro]
            modifie = modifie or len(g["macros"]) != avant
        cachees = valeur.setdefault("hiddenMacros", [])
        if macro not in cachees:
            cachees.append(macro)
            modifie = True

    # Changement de filament : seulement pendant une impression (en cours ou en pause)
    for g in groupes.values():
        for m in g.get("macros", []):
            if m.get("name") == "CHANGEMENT_FILAMENT" and m.get("showInStandby", True):
                m["showInStandby"] = False
                modifie = True
    if modifie:
        post("/server/database/item", {"namespace": "mainsail", "key": "macros", "value": valeur})
        print("groupes Mainsail mis a jour")
    else:
        print("groupes Mainsail deja a jour")
    return 0


if __name__ == "__main__":
    sys.exit(main())
