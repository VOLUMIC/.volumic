#!/usr/bin/env python3
# =============================================================================
# VyperOS - tension des courroies (20/11/2026) : frequence de vibration d'une courroie pincee,
# mesuree par l'accelerometre de la tete (fichiers ACCELEROMETER_MEASURE de Klipper).
#   courroie_freq.py <repos.csv> <pince.csv> [fmin fmax]
# repos : machine immobile (bruit des ventilateurs, de l'alimentation...) ; pince : courroie pincee.
# Le pic retenu est celui qui ressort le plus du bruit de fond entre fmin et fmax (25-250 Hz).
# Sortie JSON : {"freq": Hz, "rapport": emergence du pic, "fe": frequence d'echantillonnage}
# Lance avec le Python de Klipper (numpy).
# =============================================================================
import json
import sys

import numpy as np


def lire(chemin):
    d = np.loadtxt(chemin, comments="#", delimiter=",")
    if d.ndim != 2 or d.shape[0] < 256:
        raise ValueError("mesure trop courte : %s" % chemin)
    return d


def dsp(d, n=1024):
    """Densite spectrale (Welch, fenetre de Hann, recouvrement 50 %), somme des 3 axes."""
    t = d[:, 0]
    fe = 1.0 / np.median(np.diff(t))
    n = min(n, 2 ** int(np.log2(len(t))))
    w = np.hanning(n)
    pas = n // 2
    tot = None
    for axe in (1, 2, 3):
        x = d[:, axe] - np.mean(d[:, axe])
        segs = [x[i:i + n] * w for i in range(0, len(x) - n + 1, pas)]
        p = np.mean([np.abs(np.fft.rfft(s)) ** 2 for s in segs], axis=0)
        tot = p if tot is None else tot + p
    return np.fft.rfftfreq(n, 1.0 / fe), tot, fe


def main():
    repos, pince = lire(sys.argv[1]), lire(sys.argv[2])
    fmin = float(sys.argv[3]) if len(sys.argv) > 3 else 25.0
    fmax = float(sys.argv[4]) if len(sys.argv) > 4 else 250.0
    f, p_pince, fe = dsp(pince)
    f2, p_repos, _ = dsp(repos)
    p_repos = np.interp(f, f2, p_repos)
    bande = (f >= fmin) & (f <= min(fmax, fe / 2 * 0.9))
    if not bande.any():
        raise ValueError("bande de frequences hors de portee de l'accelerometre")
    fond = np.median(p_pince[bande])
    rapport = p_pince / (p_repos + fond * 0.05 + 1e-12)
    score = np.where(bande, rapport * np.sqrt(p_pince / (fond + 1e-12)), 0)
    i = int(np.argmax(score))
    # interpolation parabolique autour du pic (precision inferieure a la resolution)
    if 0 < i < len(f) - 1:
        a, b, c = np.log(p_pince[i - 1] + 1e-12), np.log(p_pince[i] + 1e-12), np.log(p_pince[i + 1] + 1e-12)
        dec = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        freq = f[i] + max(-0.5, min(0.5, dec)) * (f[1] - f[0])
    else:
        freq = f[i]
    print(json.dumps({"freq": round(float(freq), 1), "rapport": round(float(rapport[i]), 1),
                      "fe": round(float(fe), 1)}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"erreur": str(e)}))
        sys.exit(1)
