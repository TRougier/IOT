"""
Piège photo TrackGarden — programme principal.

Pour chaque image de la vidéo :
  1. Filtre 1 (mouvement.py) : est-ce que quelque chose bouge ?
  2. Si oui, et si la dernière capture date de plus de DELAI_CAPTURES secondes :
     Filtre 2 (ia.py) : CLIP regarde la photo.
  3. Si c'est un animal : photo enregistrée dans piege/captures/, puis
     envoyée (envoi.py) : Cloudinary pour la photo, puis un message MQTT
     pour prévenir l'appli, le serveur et l'ESP32.
     Si c'est une personne, une pièce vide ou rien de clair : photo jetée.

Touches dans la fenêtre d'aperçu :
  q : quitter
  m : afficher / masquer le masque de mouvement (utile pour régler les seuils)
"""

import logging
import time
from datetime import datetime

import cv2

import config
from envoi import Envoyeur
from ia import ClassifieurCLIP
from mouvement import DetecteurMouvement

# Logs dans le terminal, avec l'heure devant chaque ligne.
# Les bibliothèques n'affichent que leurs avertissements (WARNING), notre
# script affiche aussi ses messages d'information (INFO).
logging.basicConfig(level=logging.WARNING, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("piege")
log.setLevel(logging.INFO)

# Pendant les premières secondes, la webcam règle son exposition : l'image
# change beaucoup alors que rien ne bouge. On ignore donc ce début.
DUREE_MISE_EN_ROUTE = 2.0

# Durée d'affichage du résultat de l'IA dans l'aperçu, en secondes.
DUREE_AFFICHAGE_RESULTAT = 3.0

VERT = (0, 200, 0)
ROUGE = (0, 0, 255)
BLANC = (255, 255, 255)
ORANGE = (0, 165, 255)


def ouvrir_source(source):
    """Ouvre la webcam (index) ou le flux réseau (URL HTTP / RTSP)."""
    video = cv2.VideoCapture(source)
    if not video.isOpened():
        raise SystemExit(
            f"Impossible d'ouvrir la source vidéo « {source} ».\n"
            "Webcam du Mac : autorise le Terminal dans Réglages Système > "
            "Confidentialité et sécurité > Caméra, puis relance.\n"
            "URL : vérifie que le téléphone / la caméra est sur le même réseau."
        )
    return video


def recadrer(image, zones, marge=0.25, taille_min=224):
    """
    Découpe l'image autour de toutes les zones qui bougent (+ une marge).
    CLIP voit alors l'animal en grand au lieu d'un petit point dans le décor.
    """
    if not zones:
        return image
    hauteur, largeur = image.shape[:2]

    # Rectangle qui englobe toutes les zones en mouvement.
    x1 = min(x for x, y, l, h in zones)
    y1 = min(y for x, y, l, h in zones)
    x2 = max(x + l for x, y, l, h in zones)
    y2 = max(y + h for x, y, l, h in zones)

    # On l'agrandit (marge, et au moins taille_min px de côté), sans sortir de l'image.
    cote_l = max((x2 - x1) * (1 + 2 * marge), taille_min)
    cote_h = max((y2 - y1) * (1 + 2 * marge), taille_min)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    x1, x2 = int(max(0, cx - cote_l / 2)), int(min(largeur, cx + cote_l / 2))
    y1, y2 = int(max(0, cy - cote_h / 2)), int(min(hauteur, cy + cote_h / 2))
    return image[y1:y2, x1:x2]


def traiter_capture(image, pourcentage, zones, ia, envoyeur):
    """
    Appelée quand un mouvement déclenche une capture.
    Renvoie (texte, couleur) à afficher dans l'aperçu.
    """
    image_ia = recadrer(image, zones) if config.RECADRER else image
    garder, etiquette, confiance, scores = ia.classer(image_ia)

    # Les 3 étiquettes les plus probables, pour comprendre la décision de l'IA.
    top3 = sorted(scores.items(), key=lambda kv: -kv[1])[:3]
    detail = ", ".join(f"{e} {s:.2f}" for e, s in top3)
    log.info(f"Mouvement détecté ({pourcentage:.1f} %) -> IA : {detail}")

    if not garder:
        log.info(f"   -> ignorée ({etiquette})")
        return f"Ignore : {etiquette}", BLANC

    # Animal : on enregistre la photo entière (pas le recadrage) en local.
    # On la garde même si l'envoi échoue ensuite (copie de secours).
    maintenant = datetime.now().astimezone()  # heure locale avec le fuseau (+01:00)
    config.DOSSIER_CAPTURES.mkdir(exist_ok=True)
    nom = maintenant.strftime("%Y-%m-%d_%H-%M-%S") + f"_{etiquette or 'inconnu'}.jpg"
    chemin = config.DOSSIER_CAPTURES / nom
    cv2.imwrite(str(chemin), image)

    if etiquette:
        log.info(f"   -> ANIMAL : {etiquette} ({confiance:.2f}) -> enregistrée : captures/{nom}")
        resultat = f"{etiquette} {confiance:.2f}", VERT
    else:
        log.info(f"   -> ANIMAL non identifié ({confiance:.2f}) -> enregistrée : captures/{nom}")
        resultat = f"Animal inconnu {confiance:.2f}", ORANGE

    # Envoi vers Cloudinary + MQTT, en arrière-plan (la vidéo ne se fige pas).
    date_iso = maintenant.isoformat(timespec="seconds")  # ex. 2026-11-06T12:15:03+01:00
    envoyeur.envoyer_en_arriere_plan(chemin, etiquette, confiance, date_iso)
    return resultat


def dessiner_apercu(image, pourcentage, zones, mouvement, message, resultat):
    """Dessine les infos sur une copie de l'image (la photo enregistrée reste propre)."""
    apercu = image.copy()
    for x, y, l, h in zones:
        cv2.rectangle(apercu, (x, y), (x + l, y + h), VERT, 2)

    # Bandeau en haut. Attention : cv2.putText ne gère pas les accents.
    cv2.rectangle(apercu, (0, 0), (apercu.shape[1], 40), (0, 0, 0), -1)
    texte = f"Mouvement : {pourcentage:4.1f} %  (seuil {config.SEUIL_MOUVEMENT} %)"
    cv2.putText(apercu, texte, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, ROUGE if mouvement else BLANC, 2)
    if message:
        cv2.putText(apercu, message, (10, 75), cv2.FONT_HERSHEY_SIMPLEX, 1.0, ROUGE, 3)

    # Résultat de l'IA (espèce + score) en bas de l'image.
    if resultat:
        texte, couleur = resultat
        bas = apercu.shape[0]
        cv2.rectangle(apercu, (0, bas - 50), (apercu.shape[1], bas), (0, 0, 0), -1)
        cv2.putText(apercu, texte, (10, bas - 15), cv2.FONT_HERSHEY_SIMPLEX, 1.1, couleur, 3)
    return apercu


def main():
    log.info(f"Source vidéo : {config.SOURCE_VIDEO}")
    log.info(
        f"Réglages : seuil pixel {config.SEUIL_PIXEL}, seuil mouvement {config.SEUIL_MOUVEMENT} %, "
        f"délai {config.DELAI_CAPTURES} s"
    )

    # Chargement de l'IA avant d'ouvrir la caméra (quelques secondes).
    log.info(f"Chargement de l'IA {config.MODELE_IA}...")
    ia = ClassifieurCLIP(config.MODELE_IA, config.SEUIL_CONFIANCE, config.SEUIL_ANIMAL)
    log.info(
        f"IA prête sur « {ia.device} » (confiance min {config.SEUIL_CONFIANCE}, "
        f"recadrage {'oui' if config.RECADRER else 'non'})"
    )

    envoyeur = Envoyeur()
    log.info(f"Envoi : {envoyeur.mode()}")

    video = ouvrir_source(config.SOURCE_VIDEO)
    detecteur = DetecteurMouvement(config.SEUIL_PIXEL, config.SEUIL_MOUVEMENT)

    debut = time.time()
    derniere_capture = 0.0
    resultat, heure_resultat = None, 0.0
    afficher_masque = False
    echecs_lecture = 0

    log.info("Caméra ouverte. Touche q pour quitter, m pour le masque de mouvement.")

    while True:
        ok, image = video.read()
        if not ok:
            # Un flux réseau peut couper quelques instants : on réessaie un peu.
            echecs_lecture += 1
            if echecs_lecture >= 50:
                log.error("Plus d'image reçue de la caméra, arrêt.")
                break
            time.sleep(0.1)
            continue
        echecs_lecture = 0

        mouvement, pourcentage, zones, masque = detecteur.analyser(image)
        maintenant = time.time()
        message = ""

        if maintenant - debut < DUREE_MISE_EN_ROUTE:
            message = "Mise en route..."
        elif mouvement:
            if maintenant - derniere_capture >= config.DELAI_CAPTURES:
                derniere_capture = maintenant
                resultat = traiter_capture(image, pourcentage, zones, ia, envoyeur)
                heure_resultat = time.time()
            else:
                # Mouvement, mais la dernière capture est trop récente.
                restant = config.DELAI_CAPTURES - (maintenant - derniere_capture)
                message = f"Attente {restant:.1f} s"

        # Le résultat de l'IA reste affiché quelques secondes.
        if maintenant - heure_resultat > DUREE_AFFICHAGE_RESULTAT:
            resultat = None

        apercu = dessiner_apercu(image, pourcentage, zones, mouvement, message, resultat)
        cv2.imshow("Piege photo", apercu)
        if afficher_masque and masque is not None:
            cv2.imshow("Masque de mouvement", masque)

        touche = cv2.waitKey(1) & 0xFF
        if touche == ord("q"):
            break
        if touche == ord("m"):
            afficher_masque = not afficher_masque
            if not afficher_masque:
                cv2.destroyWindow("Masque de mouvement")

    video.release()
    cv2.destroyAllWindows()
    envoyeur.arreter()
    log.info("Piège arrêté.")


if __name__ == "__main__":
    main()
