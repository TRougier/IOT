"""
Écoute le broker MQTT et affiche chaque message reçu.

Il joue le rôle d'un abonné (comme l'appli, le serveur ou l'ESP32), pour
vérifier que les captures arrivent bien sur le broker.
Il utilise les mêmes réglages MQTT que le piège (fichier .env).

Utilisation :
    python ecouter_mqtt.py            → attend les messages (Ctrl + C pour arrêter)
    python ecouter_mqtt.py --test     → publie aussi un faux message de test
"""

import json
import sys
import uuid
from datetime import datetime

import certifi
import paho.mqtt.client as mqtt

import config


def quand_connecte(client, userdata, flags, code, proprietes):
    if code.is_failure:
        print(f"Connexion refusée : {code} (vérifie l'utilisateur et le mot de passe dans .env)")
        return
    print(f"Connecté à {config.MQTT_HOTE}. Abonné à « {config.MQTT_TOPIC} », en attente de messages…")
    client.subscribe(config.MQTT_TOPIC, qos=1)

    if "--test" in sys.argv:
        # Même format que les vrais messages du piège (voir CONTRAT.md)
        faux = {
            "speciesSlug": "renard",
            "confidence": 0.99,
            "imageUrl": "https://res.cloudinary.com/demo/image/upload/sample.jpg",
            "thumbnailUrl": "https://res.cloudinary.com/demo/image/upload/w_300/sample.jpg",
            "cloudinaryPublicId": "sample",
            "takenAt": datetime.now().astimezone().isoformat(timespec="seconds"),
            "sensorId": config.SENSOR_ID,
        }
        client.publish(config.MQTT_TOPIC, json.dumps(faux), qos=1)
        print("Faux message de test publié.")


def quand_message(client, userdata, message):
    print(f"\nMESSAGE REÇU sur « {message.topic} » :")
    try:
        print(json.dumps(json.loads(message.payload), ensure_ascii=False, indent=2))
    except ValueError:
        print(message.payload)


def main():
    if not config.MQTT_HOTE:
        raise SystemExit("MQTT_HOTE est vide dans le .env.")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"trackgarden-ecoute-{uuid.uuid4().hex[:6]}")
    if config.MQTT_UTILISATEUR:
        client.username_pw_set(config.MQTT_UTILISATEUR, config.MQTT_MOT_DE_PASSE)
    if config.MQTT_TLS:
        client.tls_set(ca_certs=certifi.where())
    client.on_connect = quand_connecte
    client.on_message = quand_message

    client.connect(config.MQTT_HOTE, config.MQTT_PORT)
    try:
        client.loop_forever()  # attend les messages jusqu'à Ctrl + C
    except KeyboardInterrupt:
        client.disconnect()
        print("\nArrêté.")


if __name__ == "__main__":
    main()
