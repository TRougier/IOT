# TrackGarden — Dossier sécurité : partie piège photo

## 1. Périmètre

Ce dossier couvre la partie **piège photo** :
- la caméra ESP32 (firmware) ;
- les programmes Python du Mac (`main.py`, `classer.py`) ;
- le broker MQTT EMQX ;
- le stockage des photos sur Cloudinary.

L'API (Render + MongoDB) et l'appli mobile sont traitées dans la partie du second développeur.

---

## 2. Ce qu'il faut protéger

| Élément | Pourquoi c'est sensible |
|---|---|
| **Photos** | Une caméra dans un jardin peut filmer des **personnes** (propriétaires, voisins, passants) : ce sont des données personnelles (RGPD). |
| **Clé secrète Cloudinary** (`API secret`) | Donne tous les droits sur le compte : lire, supprimer, remplacer toutes les photos. |
| **Identifiants MQTT** | Permettent de lire les captures et d'en **publier de fausses** dans l'appli. |
| **Mot de passe Wi-Fi** | Donne accès au réseau local. |
| **Intégrité des captures** | Une fausse capture débloquerait un animal dans la collection (triche). |

---

## 3. Analyse des risques

| # | Menace | Conséquence | Mesure en place | Niveau restant |
|---|---|---|---|---|
| 1 | Écoute du réseau (Wi-Fi public, opérateur…) | lecture des captures et des mots de passe | **chiffrement TLS** de toutes les communications | faible |
| 2 | Faux serveur (broker ou Cloudinary) qui se fait passer pour le vrai | vol des mots de passe, captures détournées | **vérification des certificats** sur le Mac et l'ESP32 | faible |
| 3 | Connexion au broker par un inconnu | lecture / publication de messages | **authentification** utilisateur + mot de passe | faible |
| 4 | Fuite des secrets via le code source | prise de contrôle des comptes | secrets dans `.env` exclu de Git ; aucune clé secrète dans l'ESP32 ni dans l'appli | faible |
| 5 | Photo d'une personne diffusée | atteinte à la vie privée | **IA qui détecte les personnes** → photo supprimée, jamais envoyée à l'appli | moyen (voir 5.3) |
| 6 | Accès aux photos par quelqu'un qui devine leur adresse | consultation de photos | **noms de fichiers aléatoires** (64 bits) | faible |
| 7 | Vol de la caméra dans le jardin | extraction du mot de passe MQTT et Wi-Fi depuis la mémoire | aucune pour l'instant | **élevé** (voir 5.1) |
| 8 | Envoi d'images sur Cloudinary par un inconnu | remplissage du compte | preset limité au dossier `trackgarden`, sans écrasement | moyen (voir 5.2) |
| 9 | Accès à la page `/photo` de l'ESP32 | voir ce que filme la caméra | accessible seulement depuis le même réseau Wi-Fi | moyen (voir 5.4) |

---

## 4. Mesures en place

### 4.1 Chiffrement des communications

Toutes les communications qui passent par Internet sont **chiffrées** :

| Liaison | Protocole |
|---|---|
| Mac / ESP32 → broker MQTT | MQTT sur **TLS** (port 8883) ; EMQX refuse les connexions non chiffrées |
| Appli → broker MQTT | WebSocket chiffrée **WSS** (port 8084) |
| Mac / ESP32 → Cloudinary | **HTTPS** |
| Appli → photos | URL **HTTPS** (`secure_url`) |

### 4.2 Vérification de l'identité des serveurs

Le chiffrement seul ne suffit pas : il faut être sûr de parler au **vrai** serveur.

- **Mac** : la bibliothèque `certifi` fournit la liste officielle des autorités de
  certification ; Python refuse un serveur dont le certificat n'est pas valide.
- **ESP32** : le firmware contient le certificat racine de l'autorité de chaque service
  (DigiCert Global Root G2 pour le broker, Amazon Root CA 1 pour Cloudinary, valables
  jusqu'en 2038). L'ESP32 récupère l'heure (NTP) **avant** de se connecter, pour vérifier
  aussi que les certificats ne sont pas expirés.

### 4.3 Authentification

- Le broker EMQX exige un **nom d'utilisateur et un mot de passe**.
- Chaque client MQTT a un **identifiant unique** (`trackgarden-piege-xxxxxx`,
  `trackgarden-esp32-xxxx`, `trackgarden-classeur`).

### 4.4 Gestion des secrets

| Secret | Où il est | Où il n'est **jamais** |
|---|---|---|
| Clé secrète Cloudinary | `.env` du Mac | ESP32, appli, Git |
| Mot de passe MQTT du piège | `.env` du Mac, `secrets.h` de l'ESP32 | appli, Git |
| Mot de passe Wi-Fi | `secrets.h` de l'ESP32 | Git |

- `.env` et `secrets.h` sont dans le `.gitignore` ; `.env.example` et `secrets.h.example`,
  **sans secret**, montrent quoi remplir.
- L'ESP32 envoie ses photos à Cloudinary **sans la clé secrète** : il utilise un
  *upload preset* non signé, qui ne permet que d'ajouter des photos (pas de lire,
  supprimer ou écraser).
- Les mots de passe du firmware sont dans `secrets.h`, **jamais publié sur Git** ;
  le code du firmware, lui, peut être publié.

### 4.5 Protection de la vie privée (« privacy by design »)

- **Détection des personnes par l'IA** : si la probabilité « personne » atteint **30 %**,
  la photo est jetée, même si un animal semble aussi présent. Le seuil est volontairement
  bas : en cas de doute, on ne garde pas.
- **Version Mac** : les photos de personnes ne quittent jamais le Mac (ni enregistrées, ni envoyées).
- **Version ESP32** : `classer.py` supprime la photo de Cloudinary en 1 à 2 secondes ;
  elle n'est jamais publiée vers l'API ni l'appli, et **aucune copie locale** n'est gardée.
- **Seules les espèces de la collection** sont gardées : tout le reste (scène vide, animal
  hors liste, image floue) est supprimé.
- **Minimisation des données** : le message MQTT contient seulement l'espèce, la confiance,
  la date, l'identifiant de la caméra et les adresses des photos. Pas de localisation,
  pas de donnée personnelle.

### 4.6 Adresses de photos impossibles à deviner

Les photos Cloudinary sont accessibles par leur adresse. Chaque nom de fichier contient
donc une **partie aléatoire** (ex. `2026-11-27_14-44-17_b1d038ab10f988fc`) : on ne peut
pas retrouver une photo en essayant des dates.

---

## 5. Limites assumées (prototype de cours)

### 5.1 Un seul utilisateur MQTT avec tous les droits

Le Mac et l'ESP32 utilisent le même utilisateur MQTT, qui peut lire et publier sur tous
les topics. Si la caméra est volée, son mot de passe peut être extrait de la mémoire
(non chiffrée) et servir à publier de fausses captures directement à l'appli.

**En production** : un utilisateur par appareil, avec des droits limités (ACL dans EMQX),
selon le principe du **moindre privilège** :

| Utilisateur | Droits |
|---|---|
| `esp32` | publier seulement sur `trackgarden/a-classer` |
| `piege` (Mac) | lire `a-classer`, publier sur `captures` |
| `serveur` (API), `appli` | lire seulement `captures` |

Un voleur ne pourrait alors envoyer que des photos « à classer », filtrées par l'IA.

### 5.2 Upload preset Cloudinary non signé

Quiconque connaît le nom du compte et du preset peut ajouter des images dans le dossier.
**En production** : l'ESP32 envoie la photo à un serveur de confiance (API) qui la dépose
sur Cloudinary avec une signature.

### 5.3 Les photos de personnes passent brièvement par Cloudinary (version ESP32)

L'ESP32 ne peut pas faire tourner l'IA : la photo est mise en ligne avant d'être analysée,
puis supprimée. Si le Mac est éteint, elle reste en ligne jusqu'au prochain lancement de
`classer.py` (avec une adresse impossible à deviner).
**En production** : petite IA embarquée sur la caméra (ex. modèle Edge Impulse
« animal / personne / rien ») pour jeter les photos de personnes **avant** l'envoi.

### 5.4 Page `/photo` de l'ESP32 sans mot de passe

Utile pour viser la caméra, mais accessible à toute personne sur le même Wi-Fi.
**En production** : la protéger par un mot de passe ou la désactiver une fois la caméra installée.

### 5.5 Secrets en clair dans le firmware

Mots de passe Wi-Fi et MQTT écrits dans le code de l'ESP32.
**En production** :
- saisie du Wi-Fi au premier démarrage (bibliothèque WiFiManager) ;
- **chiffrement de la mémoire flash** et **démarrage sécurisé** (*Flash Encryption*,
  *Secure Boot* de l'ESP32).

### 5.6 Mots de passe à renouveler

Les mots de passe ont circulé pendant le développement (messages, captures d'écran).
Ils doivent être **changés avant la mise en service** (console EMQX, partage Wi-Fi).

---

## 6. RGPD

- Une caméra qui filme un jardin peut capter des personnes : leurs images sont des
  **données personnelles**.
- Mesures prises :
  - **minimisation** : seules les photos d'animaux de la collection sont conservées ;
  - **suppression** automatique des photos de personnes ;
  - **aucune donnée d'identification** dans les messages.
- **En usage réel** :
  - orienter la caméra vers son propre terrain uniquement (pas la voie publique ni chez le voisin) ;
  - informer les personnes susceptibles d'être filmées ;
  - définir une durée de conservation des photos.

---

## 7. Synthèse

| Thème | État |
|---|---|
| Chiffrement de toutes les communications | ✅ |
| Vérification des certificats (Mac et ESP32) | ✅ |
| Authentification au broker | ✅ |
| Secrets hors du code publié, aucune clé secrète dans l'objet ni l'appli | ✅ |
| Vie privée : personnes détectées et supprimées, données minimales | ✅ |
| Adresses de photos non devinables | ✅ |
| Droits limités par appareil (ACL) | 🟡 conçu, non activé |
| Protection de l'objet contre le vol (flash chiffrée) | 🟡 identifié, non mis en place |
| Filtrage des personnes directement sur la caméra | 🟡 identifié, non mis en place |
