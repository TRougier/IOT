"""
Service IA du Mac pour l'ESP32 autonome.

L'ESP32 détecte le mouvement, envoie la photo sur Cloudinary et publie un
message sur le topic « trackgarden/a-classer ». Ce programme :
  1. est abonné à ce topic (via le broker EMQX) ;
  2. télécharge chaque photo et la donne à l'IA (CLIP, en local) ;
  3. animal      → publie la capture, avec l'espèce, sur « trackgarden/captures »
                   (l'API et l'appli la reçoivent, format de CONTRAT.md) ;
     personne    → supprime la photo de Cloudinary, rien n'est publié (vie privée) ;
     rien / flou → supprime la photo (fausse alerte), rien n'est publié.

Les photos arrivées pendant que le Mac était éteint attendent sur le broker
et sont traitées au prochain lancement (session MQTT « persistante »).

Utilisation :
    python classer.py        (Ctrl + C pour arrêter)
"""

import json
import logging
import urllib.request

import certifi
import cloudinary
import cloudinary.uploader
import cv2
import numpy as np
import paho.mqtt.client as mqtt

import config
from ia import ClassifieurCLIP

logging.basicConfig(level=logging.WARNING, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("classer")
log.setLevel(logging.INFO)

# Identifiant FIXE : le broker reconnaît ce programme d'un lancement à l'autre
# et lui garde les messages arrivés pendant son absence.
IDENTIFIANT_MQTT = "trackgarden-classeur"


def telecharger_image(url):
    """Télécharge la photo depuis Cloudinary et la renvoie en image OpenCV (BGR)."""
    with urllib.request.urlopen(url, timeout=20) as reponse:
        octets = reponse.read()
    return cv2.imdecode(np.frombuffer(octets, np.uint8), cv2.IMREAD_COLOR)


def supprimer_de_cloudinary(public_id):
    """Supprime une photo qu'on ne veut pas garder (personne, fausse alerte)."""
    try:
        cloudinary.uploader.destroy(public_id)
        log.info(f"   -> photo supprimée de Cloudinary ({public_id})")
    except Exception as erreur:
        log.error(f"   -> suppression Cloudinary impossible ({erreur})")


class Classeur:
    def __init__(self):
        log.info(f"Chargement de l'IA {config.MODELE_IA}...")
        self.ia = ClassifieurCLIP(config.MODELE_IA, config.SEUIL_CONFIANCE, config.SEUIL_ANIMAL)

        # Cloudinary : seulement pour supprimer les photos refusées
        cloudinary.config(
            cloud_name=config.CLOUDINARY_CLOUD_NAME,
            api_key=config.CLOUDINARY_API_KEY,
            api_secret=config.CLOUDINARY_API_SECRET,
            secure=True,
        )

        # clean_session=False : session persistante (messages gardés pendant l'absence)
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=IDENTIFIANT_MQTT, clean_session=False
        )
        self.client.username_pw_set(config.MQTT_UTILISATEUR, config.MQTT_MOT_DE_PASSE)
        if config.MQTT_TLS:
            self.client.tls_set(ca_certs=certifi.where())
        self.client.on_connect = self.quand_connecte
        self.client.on_message = self.quand_message

    def lancer(self):
        self.client.connect(config.MQTT_HOTE, config.MQTT_PORT)
        try:
            self.client.loop_forever()  # attend les messages jusqu'à Ctrl + C
        except KeyboardInterrupt:
            self.client.disconnect()
            log.info("Arrêté.")

    def quand_connecte(self, client, userdata, flags, code, proprietes):
        if code.is_failure:
            log.error(f"MQTT : connexion refusée ({code}). Vérifie le .env.")
            return
        client.subscribe(config.MQTT_TOPIC_A_CLASSER, qos=1)
        log.info(f"Prêt. En attente des photos sur « {config.MQTT_TOPIC_A_CLASSER} »...")

    def quand_message(self, client, userdata, message):
        """Appelée à chaque photo envoyée par l'ESP32."""
        try:
            capture = json.loads(message.payload)
            image = telecharger_image(capture["imageUrl"])
        except Exception as erreur:
            log.error(f"Message ou photo illisible ({erreur}) : ignoré")
            return

        # L'IA travaille en noir et blanc : les couleurs de la caméra GC0308
        # sont trop fausses. Testé : en couleur un pigeon est « pas clair »,
        # en noir et blanc il est bien reconnu comme un animal.
        gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        image = cv2.cvtColor(gris, cv2.COLOR_GRAY2BGR)

        garder, etiquette, confiance, _ = self.ia.classer(image)
        public_id = capture.get("cloudinaryPublicId") or "sans_nom"
        log.info(f"Photo de {capture.get('sensorId')} : {etiquette or 'animal inconnu'} ({confiance:.2f})")

        # Copie locale de chaque photo reçue, avec la décision de l'IA dans le nom
        # (ex. captures/esp32/2026-11-27_10-13-37_xxxx__piece_vide.jpg) :
        # permet de vérifier les choix de l'IA, même pour les photos supprimées.
        # Sauf les personnes : leurs photos ne sont gardées NULLE PART (vie privée).
        if etiquette != "personne":
            dossier = config.DOSSIER_CAPTURES / "esp32"
            dossier.mkdir(parents=True, exist_ok=True)
            nom = public_id.split("/")[-1]
            cv2.imwrite(str(dossier / f"{nom}__{etiquette or 'inconnu'}.jpg"), image)

        # Personne ou fausse alerte : on efface la photo, rien ne part vers l'appli
        if not garder:
            if public_id:
                supprimer_de_cloudinary(public_id)
            return

        # Animal : on complète le message de l'ESP32 avec le résultat de l'IA
        capture["speciesSlug"] = etiquette        # None → null : à identifier dans l'appli
        capture["confidence"] = round(confiance, 3)
        client.publish(config.MQTT_TOPIC, json.dumps(capture), qos=1)
        log.info(f"   -> publiée sur « {config.MQTT_TOPIC} »")


if __name__ == "__main__":
    if not config.MQTT_HOTE:
        raise SystemExit("MQTT_HOTE est vide dans le .env.")
    Classeur().lancer()
