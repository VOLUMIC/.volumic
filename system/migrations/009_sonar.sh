#!/bin/bash
# Migration 009 (16/11/2026) : sonar (maintien du Wi-Fi, mainsail-crew). Le lien /usr/local/bin/sonar
# de l'image pointe vers /home/biqu/sonar (ancien utilisateur) : le service echoue et redemarre
# toutes les 5 s, en permanence (reveils inutiles de systemd, journal rempli). sonar.conf est deja
# a "enable: false" sur VOLUMIC : le service est arrete et desactive (masque si possible :
# impossible quand le fichier du service est dans /etc/systemd/system, sans consequence).
# Retour : systemctl unmask sonar && systemctl enable --now sonar
systemctl list-unit-files --no-legend sonar.service 2>/dev/null | grep -q . || exit 0
systemctl disable --now sonar.service >/dev/null 2>&1
systemctl mask sonar.service >/dev/null 2>&1
systemctl reset-failed sonar.service >/dev/null 2>&1
exit 0
