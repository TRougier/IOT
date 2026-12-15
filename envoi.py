"""
Envoi d'une capture d'animal vers le reste du système.

Deux étapes :
  1. la photo est envoyée sur Cloudinary (HTTPS), qui renvoie une URL publique ;
  2. un petit message JSON (espèce, confiance, URL, date, capteur) est publié
     sur le broker MQTT (EMQX). Tous les abonnés le reçoivent aussitôt :
     l'appli mobile, le serveur du collègue (MongoDB) et l'ESP32 (LED).

Modes de fonctionnement (selon ce qui est rempli dans le .env) :
  - rien de rempli         → hors ligne : photo gardée seulement dans captures/
  - Cloudinary seul        → photo en ligne, URL affichée dans les logs
  - Cloudinary + MQTT      → envoi complet

L'envoi se fait dans un « thread » (en arrière-plan) : pendant qu'on attend
Internet, la vidéo continue de tourner sans se figer.
"""

import json
import logging
import threading
import uuid

import certifi
import cloudinary
import cloudinary.uploader
import paho.mqtt.client as mqtt

import config

log = logging.getLogger("piege")


class Envoyeur:
    def __init__(self):
        self.cloudinary_actif = all(
            [config.CLOUDINARY_CLOUD_NAME, config.CLOUDINARY_API_KEY, config.CLOUDINARY_API_SECRET]
        )
        self.mqtt_actif = bool(config.MQTT_HOTE)

        if self.cloudinary_actif:
            cloudinary.config(
                cloud_name=config.CLOUDINARY_CLOUD_NAME,
                api_key=config.CLOUDINARY_API_KEY,
                api_secret=config.CLOUDINARY_API_SECRET,
                secure=True,  # URL en https
            )

        if self.mqtt_actif:
            self._connecter_mqtt()

    # ---------- MQTT ----------

    def _connecter_mqtt(self):
        """Se connecte au broker une fois au démarrage (reconnexion automatique ensuite)."""
        # Chaque client MQTT doit avoir un identifiant unique sur le broker.
        identifiant = f"trackgarden-piege-{uuid.uuid4().hex[:6]}"
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=identifiant)

        if config.MQTT_UTILISATEUR:
            self.client.username_pw_set(config.MQTT_UTILISATEUR, config.MQTT_MOT_DE_PASSE)
        if config.MQTT_TLS:
            # Connexion chiffrée. certifi fournit la liste des autorités de
            # certification reconnues, pour vérifier qu'on parle au vrai broker.
            self.client.tls_set(ca_certs=certifi.where())

        self.client.on_connect = self._quand_connecte
        self.client.on_disconnect = self._quand_deconnecte

        # connect_async + loop_start : la connexion et la réception tournent
        # en arrière-plan, et paho se reconnecte tout seul en cas de coupure.
        self.client.connect_async(config.MQTT_HOTE, config.MQTT_PORT)
        self.client.loop_start()

    def _quand_connecte(self, client, userdata, flags, code, proprietes):
        if code.is_failure:
            log.error(f"MQTT : connexion refusée ({code}). Vérifie MQTT_UTILISATEUR / MQTT_MOT_DE_PASSE.")
        else:
            log.info(f"MQTT : connecté à {config.MQTT_HOTE}, topic « {config.MQTT_TOPIC} »")

    def _quand_deconnecte(self, client, userdata, flags, code, proprietes):
        if code.is_failure:
            log.warning(f"MQTT : déconnecté ({code}), reconnexion automatique…")

    def arreter(self):
        """Déconnexion propre du broker à la fermeture du piège."""
        if self.mqtt_actif:
            self.client.loop_stop()
            self.client.disconnect()

    # ---------- Envoi d'une capture ----------

    def mode(self):
        """Phrase qui décrit le mode actuel, pour les logs au démarrage."""
        if not self.cloudinary_actif:
            return "HORS LIGNE (Cloudinary non configuré) : photos gardées dans captures/"
        if not self.mqtt_actif:
            return "Cloudinary seul (MQTT_HOTE vide) : photos en ligne, rien envoyé à l'appli"
        return f"COMPLET : Cloudinary + MQTT {config.MQTT_HOTE}"

    def envoyer_en_arriere_plan(self, chemin_photo, espece, confiance, date):
        """Lance l'envoi sans bloquer la vidéo."""
        if not self.cloudinary_actif:
            return  # mode hors ligne : la photo est déjà enregistrée en local
        threading.Thread(
            target=self.envoyer, args=(chemin_photo, espece, confiance, date), daemon=True
        ).start()

    def envoyer(self, chemin_photo, espece, confiance, date):
        """Envoie la photo sur Cloudinary, puis le message MQTT. Ne plante jamais le piège."""
        # 1. Photo → Cloudinary
        try:
            reponse = cloudinary.uploader.upload(
                str(chemin_photo),
                folder=config.CLOUDINARY_DOSSIER,  # dossier dans Cloudinary
                # nom du fichier sans .jpg + une partie aléatoire : les photos
                # sont publiques, on ne doit pas pouvoir deviner leur adresse.
                public_id=f"{chemin_photo.stem}_{uuid.uuid4().hex[:16]}",
            )
            image_url = reponse["secure_url"]
            public_id = reponse["public_id"]  # ex. trackgarden/2026-11-06_12-15-03_renard_9f2c4e1a7b3d5c80
            # Miniature : Cloudinary redimensionne à la volée si on ajoute une
            # « transformation » dans l'URL (w_300 = 300 px de large).
            miniature_url = image_url.replace("/upload/", "/upload/w_300/", 1)
            log.info(f"   -> Cloudinary OK : {image_url}")
        except Exception as erreur:
            log.error(f"   -> Cloudinary ÉCHEC ({erreur}) : photo gardée en local seulement")
            return

        if not self.mqtt_actif:
            return

        # 2. Message → broker MQTT (format décrit dans CONTRAT.md).
        # Les noms des champs sont ceux du modèle « Photo » de l'API (MongoDB).
        message = {
            "speciesSlug": espece,          # None devient null en JSON : à identifier dans l'appli
            "confidence": round(confiance, 3),
            "imageUrl": image_url,
            "thumbnailUrl": miniature_url,
            "cloudinaryPublicId": public_id,
            "takenAt": date,
            "sensorId": config.SENSOR_ID,   # quel piège a pris la photo
        }
        # qos=1 : le broker confirme la réception (le message n'est pas perdu en route).
        info = self.client.publish(config.MQTT_TOPIC, json.dumps(message), qos=1)
        try:
            info.wait_for_publish(timeout=10)
            log.info(f"   -> MQTT OK : message publié sur « {config.MQTT_TOPIC} »")
        except Exception as erreur:
            log.error(f"   -> MQTT ÉCHEC ({erreur}) : broker injoignable ?")
