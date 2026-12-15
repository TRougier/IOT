"""
Filtre 2 : reconnaissance de l'animal avec CLIP (classification « zero-shot »).

CLIP a appris à dire à quel point une image correspond à une phrase.
On lui donne la photo + une phrase par étiquette (nos espèces, « un animal »
et les étiquettes à ignorer) ; il renvoie une probabilité par phrase
(le total fait 1). On n'a jamais eu à l'entraîner sur nos animaux.

Le modèle tourne sur le Mac (puce M4, device « mps ») : aucun appel internet,
sauf le téléchargement du modèle la toute première fois.
"""

import logging

import cv2
import numpy as np
import torch
import transformers
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

from especes import A_IGNORER, AUTRE_ANIMAL, ESPECES

# Terminal plus lisible : pas de barre de progression ni d'avertissements
# techniques de Hugging Face (sans conséquence pour nous).
transformers.utils.logging.disable_progress_bar()
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

# Si la probabilité « personne » dépasse ce seuil, on jette la photo même si
# un animal semble présent : la vie privée passe avant tout.
SEUIL_PERSONNE = 0.3


class ClassifieurCLIP:
    def __init__(self, nom_modele, seuil_confiance, seuil_animal):
        self.seuil_confiance = seuil_confiance  # en dessous : espèce inconnue (None)
        self.seuil_animal = seuil_animal        # en dessous : image pas claire, ignorée

        # Puce graphique du Mac si disponible, sinon le processeur.
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"

        # On lit d'abord le modèle dans le cache du Mac (~/.cache/huggingface) :
        # aucun accès internet. S'il n'y est pas encore (1re fois), on le télécharge.
        try:
            self.modele = CLIPModel.from_pretrained(nom_modele, local_files_only=True)
            self.processeur = CLIPProcessor.from_pretrained(nom_modele, local_files_only=True)
        except OSError:
            print(f"Premier lancement : téléchargement du modèle {nom_modele}...")
            self.modele = CLIPModel.from_pretrained(nom_modele)
            self.processeur = CLIPProcessor.from_pretrained(nom_modele)
        self.modele = self.modele.to(self.device)
        self.modele.eval()  # mode « utilisation » (pas d'entraînement)

        # Toutes les étiquettes dans une seule liste, dans le même ordre que les phrases.
        self.etiquettes = list(ESPECES) + ["autre_animal"] + list(A_IGNORER)
        self.phrases = (
            [phrase for _, phrase in ESPECES.values()] + [AUTRE_ANIMAL] + list(A_IGNORER.values())
        )

        # Le tout premier calcul sur la puce est lent (~2 s) : on le fait dès
        # maintenant sur une image noire, pour que la 1re vraie capture soit rapide.
        self.scores(np.zeros((224, 224, 3), np.uint8))

    def scores(self, image_bgr):
        """Renvoie {étiquette: probabilité} pour une image OpenCV (BGR)."""
        # OpenCV range les couleurs en BGR, CLIP attend une image PIL en RGB.
        image = Image.fromarray(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB))

        entrees = self.processeur(text=self.phrases, images=image, return_tensors="pt", padding=True)
        entrees = entrees.to(self.device)

        with torch.no_grad():  # pas besoin de calculer de gradients (pas d'entraînement)
            sortie = self.modele(**entrees)
        probas = sortie.logits_per_image.softmax(dim=1)[0].tolist()

        return dict(zip(self.etiquettes, probas))

    def classer(self, image_bgr):
        """
        Renvoie (garder, etiquette, confiance, scores) :
          - garder    : True si on garde la photo (c'est un animal)
          - etiquette : si gardée → identifiant de l'espèce, ou None si inconnue
                        sinon     → la raison du rejet (« personne », « pas_clair »…)
          - confiance : probabilité de l'étiquette la plus probable (0 à 1)
          - scores    : toutes les probabilités (pour les logs)
        """
        scores = self.scores(image_bgr)
        meilleure = max(scores, key=scores.get)
        confiance = scores[meilleure]

        # 1. Une personne sur la photo (même un peu) → jamais gardée.
        if scores["personne"] >= SEUIL_PERSONNE:
            return False, "personne", scores["personne"], scores

        # 2. CLIP pense voir une pièce vide ou rien de particulier → ignorée.
        if meilleure in A_IGNORER:
            return False, meilleure, confiance, scores

        # 3. Même la meilleure étiquette est faible : CLIP ne voit rien de clair.
        if confiance < self.seuil_animal:
            return False, "pas_clair", confiance, scores

        # 4. Un animal qui n'est pas dans notre liste (chien, vache…) → pas gardé :
        #    il ne correspond à aucune case de la collection.
        if meilleure == "autre_animal":
            return False, "autre_animal", confiance, scores

        # 5. Une espèce de la liste. Espèce donnée seulement si on en est assez sûr.
        #    (Avec SEUIL_ANIMAL = SEUIL_CONFIANCE = 0.6, ce cas « None » n'arrive plus :
        #    sous 0.6, la photo a déjà été jetée à l'étape 3.)
        if confiance < self.seuil_confiance:
            return True, None, confiance, scores
        return True, meilleure, confiance, scores
