#!/usr/bin/env python3
# VyperOS controle - analyse d'un fichier de resonances (TEST_RESONANCES) avec le module officiel
# de Klipper (klippy/extras/shaper_calibrate.py), sans matplotlib ni modification de Klipper.
#   ~/klippy-env/bin/python analyse_shaper.py resonances_x.csv [square_corner_velocity]  -> JSON
import importlib, inspect, json, os, re, sys
import numpy as np
KLIPPER = os.environ.get("VYPER_KLIPPER", os.path.join(os.environ.get("VYPER_HOME", "/home/Volumic"), "klipper"))
sys.path.append(os.path.join(KLIPPER, "klippy"))
sc = importlib.import_module(".shaper_calibrate", "extras")


def main(fichier):
    with open(fichier) as fh:
        for entete in fh:
            if not entete.startswith("#"):
                break
    data = np.genfromtxt(fichier, dtype=np.float64, skip_header=1, comments="#", delimiter=",", filling_values=0.)
    cd = sc.CalibrationData(name=fichier, freq_bins=data[:, 0], psd_sum=data[:, 4],
                            psd_x=data[:, 1], psd_y=data[:, 2], psd_z=data[:, 3])
    cd.set_numpy(np)
    if ",shapers:" not in entete:
        cd.normalize_to_frequencies()
    lignes = []
    helper = sc.ShaperCalibrate(printer=None)
    params = inspect.signature(helper.find_best_shaper).parameters
    kw = {k: None for k in ("shapers", "damping_ratio", "scv", "shaper_freqs", "max_smoothing",
                            "max_vibrations", "test_damping_ratios", "max_freq") if k in params}
    if "max_freq" in kw:
        kw["max_freq"] = 200.
    if "scv" in kw:
        kw["scv"] = float(sys.argv[2]) if len(sys.argv) > 2 else 5.
    if "logger" in params:
        kw["logger"] = lignes.append
    best, tous = helper.find_best_shaper(cd, **kw)
    res = {"vibrations": {}, "lissage": {}, "accel_max": {}, "frequences": {}, "recommande": None,
           "sortie": "\n".join(lignes)}
    for s in tous:
        res["frequences"][s.name] = round(float(s.freq), 1)
        res["vibrations"][s.name] = round(float(s.vibrs) * 100., 1)
        res["lissage"][s.name] = round(float(s.smoothing), 3)
        res["accel_max"][s.name] = int(round(float(s.max_accel) / 100.) * 100)
    if best:
        res["recommande"] = (best.name, round(float(best.freq), 1))
    print(json.dumps(res))


if __name__ == "__main__":
    main(sys.argv[1])
