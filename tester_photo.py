"""
Teste l'IA sur une ou plusieurs photos, sans webcam.

Utilisation :
    python tester_photo.py photo1.jpg photo2.jpg ...

Affiche, pour chaque photo, la décision du piège et les scores de CLIP.
Pratique pour vérifier l'IA avec des photos d'animaux téléchargées.
"""

import sys

import cv2

import config
from ia import ClassifieurCLIP


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Utilisation : python tester_photo.py photo1.jpg [photo2.jpg ...]")

    print(f"Chargement de l'IA {config.MODELE_IA}...")
    ia = ClassifieurCLIP(config.MODELE_IA, config.SEUIL_CONFIANCE, config.SEUIL_ANIMAL)

    for chemin in sys.argv[1:]:
        image = cv2.imread(chemin)
        if image is None:
            print(f"\n{chemin} : impossible de lire l'image (formats acceptés : jpg, png…)")
            continue

        garder, etiquette, confiance, scores = ia.classer(image)
        if not garder:
            decision = f"IGNORÉE ({etiquette})"
        elif etiquette:
            decision = f"ANIMAL : {etiquette} ({confiance:.2f})"
        else:
            decision = f"ANIMAL non identifié ({confiance:.2f}) -> espece = null"

        print(f"\n{chemin}\n  Décision : {decision}")
        # Toutes les étiquettes, de la plus probable à la moins probable.
        for nom, score in sorted(scores.items(), key=lambda kv: -kv[1]):
            barre = "#" * round(score * 30)
            print(f"  {nom:13} {score:.2f}  {barre}")


if __name__ == "__main__":
    main()
