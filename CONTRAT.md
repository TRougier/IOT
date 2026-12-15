# Contrat piège photo → TrackGarden (MQTT)

Ce document décrit **ce que le piège photo publie** sur le broker MQTT.
Les noms des champs sont **ceux du modèle `Photo` de l'API** (Mongoose) :
le serveur peut enregistrer le message tel quel avec `Photo.create(...)`.

## Vue d'ensemble

```
Piège photo (Python, Mac)
  1. détecte un mouvement, l'IA (en local) reconnaît un animal
  2. envoie la photo sur Cloudinary            → URL de l'image + miniature
  3. publie un message JSON sur le broker MQTT (topic trackgarden/captures)
                         │
                 Broker EMQX (en ligne)
          ┌──────────────┼───────────────┐
          ▼              ▼               ▼
   Serveur (API)     Appli mobile     ESP32 (Wokwi)
   → Photo.create    → affiche en     → LED selon
     (MongoDB)         temps réel       la rareté
```

**Avec la caméra ESP32 autonome**, il y a une étape de plus, invisible pour l'API et l'appli :

```
ESP32-CAM ── photo ──► Cloudinary
    └── MQTT « trackgarden/a-classer » ──► classer.py (Mac, IA CLIP)
                                              └── MQTT « trackgarden/captures » ──► API, appli
```

L'API et l'appli ne lisent **que `trackgarden/captures`** : le message y a le même format,
quelle que soit la caméra (`sensorId` vaut alors `esp32-cam-01`).

- Le piège ne publie **que des animaux**. Les photos de personnes sont jetées
  sur le Mac et ne partent jamais (vie privée).
- Le message ne contient **pas la photo**, seulement ses URL Cloudinary.
- Le piège n'appelle **aucune route HTTP** : pas besoin de `POST /photos`.

---

## ⚠️ À modifier côté API

1. **`speciesSlug` doit accepter `null`** (animal que l'IA n'a pas su identifier) :
   ```ts
   speciesSlug: { type: String, default: null, lowercase: true, trim: true },
   ```
   Aujourd'hui il est `required: true` : MongoDB refuserait ces captures.
2. **S'abonner au topic MQTT** et créer une `Photo` à chaque message (code plus bas).
3. **Ajouter une route pour identifier un animal**, ex. `PATCH /photos/:id`
   avec `{ "speciesSlug": "chat" }` (appelée par l'appli).
4. **Rareté des espèces** : le tableau plus bas propose une rareté ; à valider ou à fournir par l'API.

---

## Connexion au broker

| Info | Valeur |
|---|---|
| Broker | EMQX Serverless |
| Adresse | `v0a1cd16.ala.eu-central-1.emqxsl.com` |
| Port MQTT chiffré (serveur Node, ESP32) | `8883` → `mqtts://…:8883` |
| Port WebSocket chiffré (appli mobile) | `8084` → `wss://…:8084/mqtt` |
| Topic | `trackgarden/captures` |
| Identifiants | un utilisateur par appareil, créé dans la console EMQX (donnés à part, jamais dans ce fichier) |

EMQX Serverless n'accepte **que les connexions chiffrées (TLS)** : pas de port 1883.

| Utilisateur | Utilisé par | Droits sur `trackgarden/captures` |
|---|---|---|
| `piege` | le piège photo | publier |
| `serveur` | l'API | lire (s'abonner) |
| `appli` | l'appli mobile | lire (s'abonner) |
| `esp32` | l'ESP32 | lire (s'abonner) |

Le mot de passe de l'appli se retrouve dans l'appli et peut être extrait :
c'est pour ça qu'il n'a que le droit de **lire** (jamais publier de fausses captures).

---

## Le message publié

**Topic :** `trackgarden/captures` · **QoS :** 1 · **Format :** JSON (UTF-8)

| Champ | Type | Description |
|---|---|---|
| `speciesSlug` | string **ou `null`** | identifiant de l'espèce (liste plus bas), ou `null` si l'IA n'est pas sûre |
| `confidence` | number (0 à 1) | certitude de l'IA, ex. `0.95` = sûre à 95 % |
| `imageUrl` | string | URL https Cloudinary de l'image complète |
| `thumbnailUrl` | string | URL https Cloudinary de la miniature (300 px de large) |
| `cloudinaryPublicId` | string | identifiant Cloudinary (pour supprimer / transformer l'image) |
| `takenAt` | string (ISO 8601 avec fuseau) | moment de la capture, ex. `2026-11-06T12:15:03+01:00` |
| `sensorId` | string | piège qui a pris la photo, ex. `piege-mac-01` |

La **rareté n'est pas envoyée** : elle se déduit de `speciesSlug` (tableau plus bas).

**Exemple : espèce reconnue**

```json
{
  "speciesSlug": "renard",
  "confidence": 0.95,
  "imageUrl": "https://res.cloudinary.com/xxxx/image/upload/v1730891703/trackgarden/2026-11-06_12-15-03_renard.jpg",
  "thumbnailUrl": "https://res.cloudinary.com/xxxx/image/upload/w_300/v1730891703/trackgarden/2026-11-06_12-15-03_renard.jpg",
  "cloudinaryPublicId": "trackgarden/2026-11-06_12-15-03_renard",
  "takenAt": "2026-11-06T12:15:03+01:00",
  "sensorId": "piege-mac-01"
}
```

**Exemple : animal à identifier à la main**

```json
{
  "speciesSlug": null,
  "confidence": 0.47,
  "imageUrl": "https://res.cloudinary.com/xxxx/image/upload/v1730891750/trackgarden/2026-11-06_12-15-50_inconnu.jpg",
  "thumbnailUrl": "https://res.cloudinary.com/xxxx/image/upload/w_300/v1730891750/trackgarden/2026-11-06_12-15-50_inconnu.jpg",
  "cloudinaryPublicId": "trackgarden/2026-11-06_12-15-50_inconnu",
  "takenAt": "2026-11-06T12:15:50+01:00",
  "sensorId": "piege-mac-01"
}
```

---

## État du piège (en ligne / hors ligne)

| | |
|---|---|
| Topic | `trackgarden/etat/piege-1` |
| Message | `online` ou `offline` (texte simple, **retenu** par le broker) |

- À chaque connexion au broker, l'ESP32 publie `online` (retain).
- À la connexion, l'ESP32 déclare aussi un **message de dernière volonté** (LWT) :
  `offline`, QoS 1, retain. S'il disparaît sans prévenir (courant coupé, Wi-Fi perdu),
  le broker publie lui-même `offline`, environ 20 secondes plus tard.
- Si la connexion tombe, l'ESP32 réessaie toutes les 5 secondes.

## Les espèces

Ces slugs sont **exactement** ce qui est écrit dans `speciesSlug`.
Ils sont définis à un seul endroit côté piège : `piege/especes.py`.
Pour obtenir la liste à jour en JSON : `python especes.py`.

La liste vient de l'API. La **rareté est une proposition** du piège (utilisée
par l'ESP32 pour la couleur de la LED) : à valider ou remplacer par celle de l'API.

| `speciesSlug` | Nom affiché | Rareté proposée |
|---|---|---|
| `chat` | Chat | commun |
| `merle` | Merle | commun |
| `mesange` | Mésange | commun |
| `rouge-gorge` | Rouge-gorge | commun |
| `moineau` | Moineau | commun |
| `pie` | Pie | commun |
| `pigeon-ramier` | Pigeon ramier | commun |
| `tourterelle` | Tourterelle | commun |
| `ecureuil` | Écureuil | rare |
| `herisson` | Hérisson | rare |
| `lapin` | Lapin | rare |
| `mulot` | Mulot | rare |
| `geai` | Geai | rare |
| `pic-vert` | Pic vert | rare |
| `canard` | Canard | rare |
| `grenouille` | Grenouille | rare |
| `lezard` | Lézard | rare |
| `renard` | Renard | légendaire |
| `fouine` | Fouine | légendaire |
| `blaireau` | Blaireau | légendaire |
| `chevreuil` | Chevreuil | légendaire |
| `chouette` | Chouette | légendaire |
| `tortue` | Tortue | légendaire |

- Slugs en minuscules, **sans accents**, mots séparés par un tiret (`pigeon-ramier`).
- Toute nouvelle espèce sera ajoutée partout en même temps (piège, API, appli, ESP32).

## `speciesSlug = null` : capture à identifier

**Réglage actuel : le piège n'envoie plus de `null`.** Une photo n'est envoyée que si
l'IA reconnaît une espèce de la liste avec au moins 60 % de confiance ; sinon elle est
supprimée (y compris les animaux hors liste : chien, vache…).

`null` reste possible si on règle le piège autrement (`SEUIL_ANIMAL` plus bas que
`SEUIL_CONFIANCE` dans son `.env`) : il signifie alors « c'est bien un animal, mais
l'IA n'est pas assez sûre de l'espèce ». Garder `speciesSlug` nullable côté API.

Côté appli :
1. afficher la capture comme « animal à identifier » ;
2. laisser l'utilisateur choisir l'espèce dans la liste ci-dessus ;
3. enregistrer ce choix via l'API (`PATCH /photos/:id`).

---

## Côté API (Node.js) : enregistrer chaque capture

MQTT ne garde rien en mémoire : si l'appli est fermée, elle rate le message.
C'est l'API, abonnée en permanence, qui garde l'historique dans MongoDB.

```ts
import mqtt from 'mqtt'; // npm install mqtt
import { Photo } from './models/photo.ts';

const client = mqtt.connect('mqtts://v0a1cd16.ala.eu-central-1.emqxsl.com:8883', {
  username: 'serveur',
  password: process.env.MQTT_MOT_DE_PASSE, // dans le .env, jamais dans le code
});

client.on('connect', () => client.subscribe('trackgarden/captures', { qos: 1 }));

client.on('message', async (_topic, contenu) => {
  try {
    const capture = JSON.parse(contenu.toString());
    await Photo.create(capture); // les champs correspondent déjà au modèle
  } catch (erreur) {
    console.error('Capture refusée :', erreur); // JSON invalide ou validation Mongoose
  }
});
```

Les routes existantes `GET /photos/latest` et `GET /photos/:id` servent à l'appli
pour l'historique (captures arrivées pendant que l'appli était fermée).

## Côté appli (React Native / Expo) : temps réel

Un téléphone passe par une **WebSocket chiffrée** (port `8084`, chemin `/mqtt`) :

```js
import mqtt from "mqtt";

const client = mqtt.connect("wss://v0a1cd16.ala.eu-central-1.emqxsl.com:8084/mqtt", {
  username: "appli",
  password: "…", // utilisateur en lecture seule
});

client.on("connect", () => client.subscribe("trackgarden/captures"));

client.on("message", (topic, contenu) => {
  const capture = JSON.parse(contenu.toString());
  // bannière « Renard capturé ! », miniature, case de la collection débloquée…
  afficherNouvelleCapture(capture);
});
```

Avec Expo, la bibliothèque `mqtt` peut demander quelques compléments
(polyfills `buffer`, `process`…) : voir la doc de `mqtt` pour React Native.

**Afficher la date :**

```js
new Date(capture.takenAt).toLocaleString("fr-FR", {
  day: "numeric", month: "long", hour: "2-digit", minute: "2-digit",
}); // → "6 novembre à 12:15"
```

**Afficher la photo :** `<Image source={{ uri: capture.thumbnailUrl }} />` dans les listes,
`imageUrl` en plein écran.

---

## Tester sans le piège

Avec l'outil gratuit **MQTTX** (mqttx.app) :
1. nouvelle connexion : hôte `v0a1cd16.ala.eu-central-1.emqxsl.com`, port `8883`,
   SSL/TLS activé, utilisateur et mot de passe ;
2. s'abonner à `trackgarden/captures` pour voir les captures arriver ;
3. ou publier un des exemples JSON ci-dessus sur ce topic pour tester l'API et l'appli.
