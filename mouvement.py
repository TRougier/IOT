"""
Filtre 1 : détection de mouvement par différence entre images successives.

Principe :
  1. on passe l'image en niveaux de gris et on la floute (pour ignorer le
     bruit de la caméra) ;
  2. on compare pixel par pixel avec l'image précédente ;
  3. les pixels qui ont changé de plus de SEUIL_PIXEL deviennent blancs
     (c'est le « masque ») ;
  4. si les pixels blancs dépassent SEUIL_MOUVEMENT % de l'image, il y a mouvement.
"""

import cv2

# On travaille sur une image réduite : plus rapide, et le pourcentage ne
# dépend pas de la résolution de la caméra.
LARGEUR_ANALYSE = 500


class DetecteurMouvement:
    def __init__(self, seuil_pixel, seuil_mouvement):
        self.seuil_pixel = seuil_pixel
        self.seuil_mouvement = seuil_mouvement
        self.image_precedente = None

    def _preparer(self, image):
        """Réduit l'image, la passe en gris et la floute."""
        hauteur, largeur = image.shape[:2]
        echelle = LARGEUR_ANALYSE / largeur
        petite = cv2.resize(image, (LARGEUR_ANALYSE, int(hauteur * echelle)))
        gris = cv2.cvtColor(petite, cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(gris, (21, 21), 0), echelle

    def analyser(self, image):
        """
        Compare l'image avec la précédente.

        Renvoie (mouvement, pourcentage, zones, masque) :
          - mouvement   : True si le seuil est dépassé
          - pourcentage : part de l'image qui a changé (0 à 100)
          - zones       : rectangles (x, y, l, h) des zones en mouvement,
                          en coordonnées de l'image d'origine
          - masque      : image noir et blanc des pixels changés (pour le réglage)
        """
        gris, echelle = self._preparer(image)

        # Première image : rien à comparer.
        if self.image_precedente is None:
            self.image_precedente = gris
            return False, 0.0, [], None

        difference = cv2.absdiff(self.image_precedente, gris)
        self.image_precedente = gris

        # Pixel changé -> blanc (255), sinon noir (0).
        _, masque = cv2.threshold(difference, self.seuil_pixel, 255, cv2.THRESH_BINARY)
        # On « épaissit » les zones blanches pour boucher les petits trous.
        masque = cv2.dilate(masque, None, iterations=2)

        pourcentage = 100 * cv2.countNonZero(masque) / masque.size
        mouvement = pourcentage >= self.seuil_mouvement

        # Rectangles autour des zones en mouvement (pour l'affichage).
        contours, _ = cv2.findContours(masque, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        zones = []
        for contour in contours:
            if cv2.contourArea(contour) < 300:  # on ignore les toutes petites taches
                continue
            x, y, l, h = cv2.boundingRect(contour)
            zones.append(tuple(int(v / echelle) for v in (x, y, l, h)))

        return mouvement, pourcentage, zones, masque
