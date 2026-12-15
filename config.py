"""
Réglages du piège photo, lus depuis le fichier .env.

Tous les paramètres sont regroupés ici : le reste du code importe ce module
au lieu de lire le .env lui-même.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Dossier du script (piege/), pour que les chemins marchent d'où qu'on lance le script.
DOSSIER = Path(__file__).resolve().parent

# Charge piege/.env s'il existe (sinon on garde les valeurs par défaut ci-dessous).
load_dotenv(DOSSIER / ".env")


def _source_video():
    """Un nombre (« 0 ») = index de webcam ; sinon une URL HTTP ou RTSP."""
    valeur = os.getenv("SOURCE_VIDEO", "0").strip()
    return int(valeur) if valeur.isdigit() else valeur


SOURCE_VIDEO = _source_video()

# Détection de mouvement
SEUIL_PIXEL = int(os.getenv("SEUIL_PIXEL", "25"))
SEUIL_MOUVEMENT = float(os.getenv("SEUIL_MOUVEMENT", "1.0"))  # en % de l'image
DELAI_CAPTURES = float(os.getenv("DELAI_CAPTURES", "3"))  # en secondes

# IA (CLIP)
MODELE_IA = os.getenv("MODELE_IA", "openai/clip-vit-base-patch32")
SEUIL_CONFIANCE = float(os.getenv("SEUIL_CONFIANCE", "0.6"))  # sinon espèce inconnue
SEUIL_ANIMAL = float(os.getenv("SEUIL_ANIMAL", "0.6"))  # sinon photo ignorée
# Recadrer la photo sur la zone qui bouge avant de la donner à CLIP (1 = oui, 0 = non)
RECADRER = os.getenv("RECADRER", "1") == "1"

# Cloudinary (stockage des photos). Vide = mode hors ligne.
CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "").strip()
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "").strip()
CLOUDINARY_DOSSIER = os.getenv("CLOUDINARY_DOSSIER", "trackgarden").strip()

# Broker MQTT (EMQX). MQTT_HOTE vide = rien envoyé à l'appli.
MQTT_HOTE = os.getenv("MQTT_HOTE", "").strip()
MQTT_PORT = int(os.getenv("MQTT_PORT", "8883"))
MQTT_TLS = os.getenv("MQTT_TLS", "1") == "1"  # 1 = connexion chiffrée (obligatoire chez EMQX)
MQTT_UTILISATEUR = os.getenv("MQTT_UTILISATEUR", "").strip()
MQTT_MOT_DE_PASSE = os.getenv("MQTT_MOT_DE_PASSE", "").strip()
MQTT_TOPIC = os.getenv("MQTT_TOPIC", "trackgarden/captures").strip()
# Photos envoyées par l'ESP32 autonome, en attente de l'IA (lu par classer.py)
MQTT_TOPIC_A_CLASSER = os.getenv("MQTT_TOPIC_A_CLASSER", "trackgarden/a-classer").strip()

# Identifiant de ce piège (champ sensorId de l'API), utile s'il y a plusieurs pièges
SENSOR_ID = os.getenv("SENSOR_ID", "piege-mac-01").strip()

# Dossier où sont enregistrées les photos en local
DOSSIER_CAPTURES = DOSSIER / "captures"
