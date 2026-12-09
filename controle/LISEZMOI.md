# Contrôle de fin de chaîne VyperOS

Lancement : écran, menu **Contrôle machine** (code production dans `config.json`), saisie du numéro
de série (clavier ou douchette USB) et de l'opérateur, mode **Production** (complet) ou
**Diagnostic** (rapide, sans PID ni parcours à vitesse maximale ni étapes manuelles).

À la main (SSH) : `~/klippy-env/bin/python ~/printer_data/config/.volumic/controle/controle_machine.py --mode diagnostic --serie 2026000000 --operateur nom [--etapes systeme,sonde]`

## Fichiers
| Fichier | Rôle |
|---|---|
| `controle_machine.py` | orchestrateur (API Moonraker), état dans `/tmp/vyper_controle/etat.json`, rapport |
| `controle.cfg` | inclus par les `model_*.cfg` : dossier `~/printer_data/config/controle/actif/` (accéléromètre USB activé pendant le contrôle) |
| `modeles.json` | par `machinetype` (macro VOLUMIC_Type) : nom, type ERP, températures d'essai, macros du palpeur, commandes LED |
| `seuils/defaut.json`, `seuils/<id>.json` | seuils min / max / alerte par mesure ; `null` = à définir (verdict gris) ; clés `_...` = réglages des étapes |
| `libelles_fr.json` | textes (écran et rapport) |
| `config.json` | code production |
| `~/KlipperScreen/panels/controle_machine.py` | panneau de l'écran |

## Étapes
identite, systeme, temperatures (à froid), camera, ecran (mire), son_led, usb, origines (répétabilité),
pas_perdus (parcours à vitesse/accélération maximales puis comparaison des positions moteur à l'origine),
nivellement (QGL / Z_TILT), sonde (PROBE_ACCURACY), maillage, resonances (bruit de l'accéléromètre,
X/Y, courroies A/B en CoreXY, filtre et accélération maximale par l'analyse officielle de Klipper),
tmc (défauts, courants, températures), chauffe (temps, stabilité, dépassement, PID en production,
vitesses des ventilateurs à tachymètre), ventilateurs, extrusion (par tête) et capteurs de filament.

## Rapports
`~/printer_data/config/controle/<serie>_<AAAAMMJJ-HHMM>/` : `rapport.html` (lisible, graphiques
intégrés), `rapport.json` (toutes les valeurs brutes), `.svg`, `resonances_*.csv`, images caméra.
`~/printer_data/config/controle/identite.json` : numéro de série et modèle de la machine.

## Sécurité
- Refus si une impression est en cours ; arrêt possible à tout moment (bouton de l'écran) ;
  fin ou arrêt : chauffes coupées, ventilateurs remis, moteurs relâchés, accéléromètre désactivé.
- Rien n'est enregistré dans `printer.cfg` (PID, filtres, maillage : mesurés et notés seulement).
- Le maillage de contrôle est un profil temporaire `controle_vyperos`, le profil `default` est rechargé.
