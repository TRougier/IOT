# TrackGarden — Documentation technique : partie piège photo

## 1. Ce que nous avons construit

TrackGarden est une application mobile où l'on collectionne les animaux de son jardin, un peu comme dans Pokémon GO. Ma partie est le **piège photo** : l'objet connecté qui repère un animal dans le jardin, le prend en photo, le reconnaît, puis l'envoie à l'application.

L'application mobile et le serveur (API) ont été faits par l'autre membre du groupe. Nos deux parties communiquent par des messages MQTT dont le format a été fixé ensemble.

## 2. Le fonctionnement en bref

Voici ce qui se passe quand un animal passe devant la caméra :

- la caméra (une carte ESP32) voit que l'image a changé : il y a du mouvement ;
- elle prend une photo et l'envoie sur Cloudinary, un service gratuit qui stocke les images en ligne ;
- elle prévient ensuite le Mac par un message MQTT : « une nouvelle photo est à analyser » ;
- sur le Mac, le programme classer.py télécharge la photo et la donne à une intelligence artificielle (CLIP) qui reconnaît l'animal ;
- si c'est un animal de la collection, le Mac publie un message avec le nom de l'espèce : le serveur l'enregistre et l'application l'affiche ;
- sinon (une personne, rien, un animal inconnu), la photo est supprimée.

MQTT est un système de messagerie très utilisé pour les objets connectés. Chaque appareil se connecte à un serveur central, le broker (nous utilisons EMQX, gratuit), et reçoit les messages des sujets auxquels il est abonné. Ainsi, la caméra, le Mac, le serveur et l'application n'ont jamais besoin de se connaître directement.

Nous avons séparé le travail en deux parce que l'IA est trop lourde pour la petite carte ESP32 : la caméra fait les tâches simples (détecter, photographier, envoyer), et le Mac fait la reconnaissance.

## 3. Le matériel et les outils

La caméra est une carte **Freenove ESP32-WROVER CAM** (environ 15 €) : un petit microcontrôleur avec Wi-Fi et une caméra intégrée. Elle est alimentée en USB et programmée en C++ avec l'Arduino IDE.

Le reste tourne sur un **Mac** en Python. L'IA utilisée est **CLIP**, un modèle gratuit d'OpenAI qui sait dire à quel point une image correspond à une phrase. Son grand avantage : pas besoin de l'entraîner, il suffit de lui donner une phrase par espèce, par exemple « a photo of a fox » pour le renard. Notre collection compte 23 espèces.

Tous les services utilisés sont gratuits : Cloudinary pour les photos, EMQX pour MQTT.

## 4. Ce que nous avons fait, étape par étape

### Étape 1 : un premier piège avec la webcam du Mac

Pour commencer simplement, nous avons fait le piège entièrement sur le Mac avec sa webcam (programme main.py). Il compare chaque image de la vidéo à la précédente : si assez de pixels ont changé, il y a du mouvement. L'IA analyse alors la zone qui bouge, et si un animal est reconnu, la photo part sur Cloudinary et le message part sur MQTT. Cette version nous a permis de valider toute la chaîne jusqu'à l'application : un renard montré à la webcam a été reconnu avec 99 % de confiance.

### Étape 2 : une vraie caméra autonome avec l'ESP32

Nous avons ensuite écrit le programme de la carte ESP32 pour qu'elle fonctionne seule dans le jardin, sans être branchée au Mac. Au démarrage, elle se connecte au Wi-Fi, récupère l'heure sur Internet pour dater les photos, puis se connecte au broker MQTT. Ensuite, en boucle, elle compare chaque image à la précédente. Pour éviter les fausses alertes, le mouvement doit être vu sur deux images d'affilée, et elle attend 10 secondes entre deux photos.

Une petite page web (adresse de la carte suivie de /photo) permet de voir ce que filme la caméra, pour bien la viser.

### Étape 3 : l'IA reliée à la caméra

La carte ne pouvant pas faire tourner l'IA, nous avons écrit classer.py. Ce programme reste allumé sur le Mac et attend les photos de la caméra. Il garde une « session persistante » sur le broker : si le Mac était éteint, les photos arrivées entre-temps sont traitées au redémarrage. Une photo de la caméra arrive sur le Mac en 1 à 2 secondes.

### Étape 4 : les problèmes d'image rencontrés

Les premières photos de l'ESP32 étaient roses, puis pleines de taches vertes et violettes : le capteur de la caméra (GC0308) rend très mal les couleurs. Après plusieurs essais de correction, nous avons choisi de passer les photos en **noir et blanc**. Le test l'a confirmé : sur une même photo de pigeon, l'IA ne reconnaissait rien en couleur, mais reconnaissait un animal en noir et blanc. Beaucoup de vrais pièges photo fonctionnent d'ailleurs en noir et blanc.

Les photos étaient aussi **à l'envers**, à cause du sens de montage de la caméra sur la carte. Une fois l'image retournée, un renard est passé de 6 % à 98 % de reconnaissance.

### Étape 5 : les règles pour garder ou jeter une photo

L'IA donne un pourcentage de ressemblance pour chaque espèce, mais aussi pour « une personne », « une pièce vide » et « un autre animal ». Nous avons fixé ces règles :

- s'il y a au moins 30 % de chances qu'une personne soit sur la photo, elle est supprimée, pour protéger la vie privée ;
- si l'IA n'est pas sûre à au moins 60 %, la photo est supprimée ;
- si c'est un animal qui n'est pas dans la collection, la photo est supprimée ;
- sinon, la photo est gardée et envoyée à l'application avec le nom de l'espèce.

### Étape 6 : la sécurité

Toutes les communications sont chiffrées (TLS) et la caméra vérifie qu'elle parle bien au vrai serveur. Les mots de passe ne sont pas mis sur Git. Le détail est dans l'onglet SECURITE.

## 5. Le message envoyé à l'application

Pour chaque animal reconnu, le Mac publie un petit message sur le sujet MQTT trackgarden/captures. Il contient le nom de l'espèce, le pourcentage de confiance, l'adresse de la photo et de sa miniature sur Cloudinary, la date de la prise de vue et le nom de la caméra. La photo elle-même n'est pas dans le message, seulement son adresse.

Le serveur de l'autre membre du groupe est abonné à ce sujet : il enregistre chaque capture dans sa base de données, et l'application les affiche. Nous avons vérifié qu'un message envoyé était bien enregistré en moins d'une seconde.

## 6. Comment le lancer

Sur le Mac, il faut installer Python et les bibliothèques du projet (pip install -r requirements.txt), puis remplir le fichier .env avec les identifiants Cloudinary et MQTT. Ensuite, il suffit de lancer python classer.py et de le laisser tourner.

Pour la caméra, on ouvre le fichier esp32_autonome.ino dans l'Arduino IDE, on copie secrets.h.example en secrets.h et on y remplit le nom et le mot de passe du Wi-Fi et le mot de passe du broker, puis on le téléverse sur la carte. Elle démarre seule dès qu'elle est alimentée.

## 7. Limites et améliorations possibles

- Le Mac doit rester allumé pour la reconnaissance : on pourrait installer classer.py sur un serveur en ligne.
- Le capteur de la caméra est de mauvaise qualité : une caméra OV2640 (environ 5 €) se branche à la place et donne de vraies couleurs.
- Le piège ne voit rien la nuit : on pourrait ajouter des LED infrarouges.
- Les feuilles ou un changement de lumière peuvent déclencher une photo pour rien : un détecteur de présence (PIR) réduirait ces fausses alertes.
- La caméra est branchée en permanence : avec une mise en veille et un réveil par détecteur, elle pourrait fonctionner sur batterie.
- Le serveur gratuit de l'API se met en veille après 15 minutes sans visite et peut alors manquer des captures.
