/*
  TrackGarden — piège photo AUTONOME (Freenove ESP32-WROVER CAM)

  L'ESP32 fonctionne seul, sans le Mac :
    1. il filme en continu et compare chaque image à la précédente ;
    2. s'il voit du mouvement, il garde la photo ;
    3. il l'envoie sur Cloudinary (HTTPS) ;
    4. il publie le message de capture sur le broker MQTT (EMQX), topic
       « trackgarden/a-classer », au format de CONTRAT.md.

  L'ESP32 ne sait pas reconnaître l'espèce (trop peu de mémoire pour une IA
  comme CLIP) : il envoie speciesSlug = null. L'IA du Mac (piege/classer.py),
  abonnée à ce topic, reconnaît l'animal et publie le résultat sur
  « trackgarden/captures », lu par l'API et l'appli.

  Pour viser : ouvrir  http://<adresse-de-l'ESP32>/photo  (une photo, à rafraîchir).

  Bibliothèques à installer (Arduino IDE > Library Manager) :
    - PubSubClient (Nick O'Leary)   → MQTT
    - ArduinoJson  (Benoit Blanchon) → lire / écrire du JSON
*/

#include "esp_camera.h"
#include "img_converters.h"   // conversion image brute → JPEG
#include <WiFi.h>
#include <WiFiClientSecure.h> // connexions chiffrées (HTTPS, MQTT TLS)
#include <HTTPClient.h>       // envoi vers Cloudinary
#include <WebServer.h>        // petite page /photo pour viser
#include <PubSubClient.h>     // client MQTT
#include <ArduinoJson.h>
#include <time.h>             // date et heure (via Internet)
#include "secrets.h"          // mots de passe Wi-Fi et MQTT (non publié)

// ---------- Wi-Fi (2,4 GHz uniquement) ----------
// Les mots de passe sont dans secrets.h (non publié sur Git).
const char* WIFI_NOM = SECRET_WIFI_NOM;
const char* WIFI_MOT_DE_PASSE = SECRET_WIFI_MOT_DE_PASSE;

// ---------- Cloudinary ----------
// « Upload preset » non signé à créer dans la console Cloudinary :
// l'ESP32 n'a pas besoin de la clé secrète (API secret).
const char* CLOUDINARY_CLOUD_NAME = "nlcx2od5";
const char* CLOUDINARY_PRESET = "trackgarden_esp32";
const char* CLOUDINARY_DOSSIER = "trackgarden";

// ---------- MQTT (EMQX) ----------
const char* MQTT_HOTE = "v0a1cd16.ala.eu-central-1.emqxsl.com";
const int   MQTT_PORT = 8883;                 // port chiffré (TLS)
const char* MQTT_UTILISATEUR = "piege";       // même utilisateur que le piège du Mac
const char* MQTT_MOT_DE_PASSE = SECRET_MQTT_MOT_DE_PASSE;  // voir secrets.h
// Les photos partent d'abord vers l'IA du Mac (classer.py), qui publie
// ensuite le résultat sur « trackgarden/captures » (lu par l'API et l'appli).
const char* MQTT_TOPIC = "trackgarden/a-classer";
const char* SENSOR_ID = "esp32-cam-01";       // nom de ce piège dans la base
// État du piège, affiché par l'appli (via l'API) : « online » à la connexion,
// « offline » publié par le broker lui-même si le piège disparaît (dernière volonté).
const char* MQTT_TOPIC_ETAT = "trackgarden/etat/piege-1";
const unsigned long DELAI_RECONNEXION = 5000;  // ms entre deux essais de reconnexion

// ---------- Certificats (sécurité) ----------
// Pour être sûr de parler au VRAI broker et au VRAI Cloudinary (et pas à un
// imposteur sur le réseau), l'ESP32 vérifie leur certificat. Il lui faut pour
// ça le certificat « racine » de l'autorité qui les a signés.
// Valables jusqu'en 2038. À changer seulement si ces services changent d'autorité.

// Broker EMQX (*.emqxsl.com) : signé par DigiCert
const char* CERTIFICAT_BROKER = R"(
-----BEGIN CERTIFICATE-----
MIIDjjCCAnagAwIBAgIQAzrx5qcRqaC7KGSxHQn65TANBgkqhkiG9w0BAQsFADBh
MQswCQYDVQQGEwJVUzEVMBMGA1UEChMMRGlnaUNlcnQgSW5jMRkwFwYDVQQLExB3
d3cuZGlnaWNlcnQuY29tMSAwHgYDVQQDExdEaWdpQ2VydCBHbG9iYWwgUm9vdCBH
MjAeFw0xMzA4MDExMjAwMDBaFw0zODAxMTUxMjAwMDBaMGExCzAJBgNVBAYTAlVT
MRUwEwYDVQQKEwxEaWdpQ2VydCBJbmMxGTAXBgNVBAsTEHd3dy5kaWdpY2VydC5j
b20xIDAeBgNVBAMTF0RpZ2lDZXJ0IEdsb2JhbCBSb290IEcyMIIBIjANBgkqhkiG
9w0BAQEFAAOCAQ8AMIIBCgKCAQEAuzfNNNx7a8myaJCtSnX/RrohCgiN9RlUyfuI
2/Ou8jqJkTx65qsGGmvPrC3oXgkkRLpimn7Wo6h+4FR1IAWsULecYxpsMNzaHxmx
1x7e/dfgy5SDN67sH0NO3Xss0r0upS/kqbitOtSZpLYl6ZtrAGCSYP9PIUkY92eQ
q2EGnI/yuum06ZIya7XzV+hdG82MHauVBJVJ8zUtluNJbd134/tJS7SsVQepj5Wz
tCO7TG1F8PapspUwtP1MVYwnSlcUfIKdzXOS0xZKBgyMUNGPHgm+F6HmIcr9g+UQ
vIOlCsRnKPZzFBQ9RnbDhxSJITRNrw9FDKZJobq7nMWxM4MphQIDAQABo0IwQDAP
BgNVHRMBAf8EBTADAQH/MA4GA1UdDwEB/wQEAwIBhjAdBgNVHQ4EFgQUTiJUIBiV
5uNu5g/6+rkS7QYXjzkwDQYJKoZIhvcNAQELBQADggEBAGBnKJRvDkhj6zHd6mcY
1Yl9PMWLSn/pvtsrF9+wX3N3KjITOYFnQoQj8kVnNeyIv/iPsGEMNKSuIEyExtv4
NeF22d+mQrvHRAiGfzZ0JFrabA0UWTW98kndth/Jsw1HKj2ZL7tcu7XUIOGZX1NG
Fdtom/DzMNU+MeKNhJ7jitralj41E6Vf8PlwUHBHQRFXGU7Aj64GxJUTFy8bJZ91
8rGOmaFvE7FBcf6IKshPECBV1/MUReXgRPTqh5Uykw7+U0b6LJ3/iyK5S9kJRaTe
pLiaWN0bfVKfjllDiIGknibVb63dDcY3fe0Dkhvld1927jyNxF1WW6LZZm6zNTfl
MrY=
-----END CERTIFICATE-----
)";

// Cloudinary (api.cloudinary.com) : signé par Amazon
const char* CERTIFICAT_CLOUDINARY = R"(
-----BEGIN CERTIFICATE-----
MIIDQTCCAimgAwIBAgITBmyfz5m/jAo54vB4ikPmljZbyjANBgkqhkiG9w0BAQsF
ADA5MQswCQYDVQQGEwJVUzEPMA0GA1UEChMGQW1hem9uMRkwFwYDVQQDExBBbWF6
b24gUm9vdCBDQSAxMB4XDTE1MDUyNjAwMDAwMFoXDTM4MDExNzAwMDAwMFowOTEL
MAkGA1UEBhMCVVMxDzANBgNVBAoTBkFtYXpvbjEZMBcGA1UEAxMQQW1hem9uIFJv
b3QgQ0EgMTCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBALJ4gHHKeNXj
ca9HgFB0fW7Y14h29Jlo91ghYPl0hAEvrAIthtOgQ3pOsqTQNroBvo3bSMgHFzZM
9O6II8c+6zf1tRn4SWiw3te5djgdYZ6k/oI2peVKVuRF4fn9tBb6dNqcmzU5L/qw
IFAGbHrQgLKm+a/sRxmPUDgH3KKHOVj4utWp+UhnMJbulHheb4mjUcAwhmahRWa6
VOujw5H5SNz/0egwLX0tdHA114gk957EWW67c4cX8jJGKLhD+rcdqsq08p8kDi1L
93FcXmn/6pUCyziKrlA4b9v7LWIbxcceVOF34GfID5yHI9Y/QCB/IIDEgEw+OyQm
jgSubJrIqg0CAwEAAaNCMEAwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMC
AYYwHQYDVR0OBBYEFIQYzIU07LwMlJQuCFmcx7IQTgoIMA0GCSqGSIb3DQEBCwUA
A4IBAQCY8jdaQZChGsV2USggNiMOruYou6r4lK5IpDB/G/wkjUu0yKGX9rbxenDI
U5PMCCjjmCXPI6T53iHTfIUJrU6adTrCC2qJeHZERxhlbI1Bjjt/msv0tadQ1wUs
N+gDS63pYaACbvXy8MWy7Vu33PqUXHeeE6V/Uq2V8viTO96LXFvKWlJbYK8U90vv
o/ufQJVtMVT8QtPHRh8jrdkPSHCa2XV4cdFyQzR1bldZwgJcJmApzyMZFo6IQ6XU
5MsI+yMRQ+hDKXJioaldXgjUkK642M4UwtBV8ob2xJNDd2ZhwLnoQdeXeGADbkpy
rqXRfboQnoZsG4q5WTP468SQvvG5
-----END CERTIFICATE-----
)";

// ---------- Réglages de la détection ----------
const int   SEUIL_PIXEL = 25;          // différence de luminosité (0-255) pour dire « ce pixel a changé »
const float SEUIL_MOUVEMENT = 2.0;     // % de pixels changés pour dire « il y a du mouvement »
const int   IMAGES_CONFIRMATION = 2;   // mouvement sur 2 images d'affilée (évite les fausses alertes)
const unsigned long DELAI_CAPTURES = 10000;  // 10 s minimum entre deux photos
const unsigned long MISE_EN_ROUTE = 5000;    // 5 s au démarrage : la caméra règle sa luminosité

// La comparaison se fait sur une petite image en noir et blanc (80 x 60) :
// c'est 16 fois moins de pixels, donc rapide, et ça gomme le « bruit » de la caméra.
const int LARGEUR_PETITE = 80;
const int HAUTEUR_PETITE = 60;
const int NB_PIXELS = LARGEUR_PETITE * HAUTEUR_PETITE;

// Correction automatique des couleurs avant l'envoi : le capteur GC0308 donne
// des images roses. Mettre false avec une meilleure caméra (ex. OV2640).
const bool CORRIGER_COULEURS = true;

// Photos en noir et blanc, comme beaucoup de vrais pièges photo. Les couleurs
// du GC0308 sont trop fausses (vert / violet) : testé, en couleur l'IA ne
// reconnaît pas un pigeon, en noir et blanc si. Remplace CORRIGER_COULEURS.
// Mettre false avec une meilleure caméra (ex. OV2640).
const bool NOIR_ET_BLANC = true;

// Sur la carte Freenove, la caméra est montée à l'envers : la photo arrive
// tête en bas. Testé : un renard à l'envers n'est pas reconnu par l'IA (6 %),
// une fois retourné il l'est (98 %). Mettre false si la caméra est fixée à l'envers.
const bool RETOURNER_IMAGE = true;

// ---------- Variables ----------
uint8_t imagePrecedente[NB_PIXELS];
uint8_t imageActuelle[NB_PIXELS];
bool premiereImage = true;
int imagesAvecMouvement = 0;
unsigned long derniereCapture = 0;

WiFiClientSecure reseauMqtt;
PubSubClient mqtt(reseauMqtt);
WebServer serveur(80);

// ===================================================================
// Caméra
// ===================================================================

bool demarrerCamera() {
  camera_config_t config = {};
  // Broches de la caméra sur la carte Freenove ESP32-WROVER
  config.pin_d0 = 4;    config.pin_d1 = 5;    config.pin_d2 = 18;   config.pin_d3 = 19;
  config.pin_d4 = 36;   config.pin_d5 = 39;   config.pin_d6 = 34;   config.pin_d7 = 35;
  config.pin_xclk = 21;
  config.pin_pclk = 22;
  config.pin_vsync = 25;
  config.pin_href = 23;
  config.pin_sccb_sda = 26;
  config.pin_sccb_scl = 27;
  config.pin_pwdn = -1;
  config.pin_reset = -1;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.xclk_freq_hz = 20000000;

  // Image brute (RGB565) : on peut lire chaque pixel pour la détection,
  // puis la convertir en JPEG seulement quand on garde la photo.
  config.pixel_format = PIXFORMAT_RGB565;
  config.frame_size = FRAMESIZE_QVGA;      // 320 x 240
  config.fb_count = 2;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;   // toujours l'image la plus récente

  return esp_camera_init(&config) == ESP_OK;
}

// Fait pivoter la photo d'un demi-tour (180°) : il suffit d'inverser l'ordre
// des pixels (le premier devient le dernier, etc.).
void retournerImage(camera_fb_t* photo) {
  if (!RETOURNER_IMAGE) {
    return;
  }
  uint16_t* pixels = (uint16_t*) photo->buf;  // 1 pixel = 2 octets
  int debut = 0;
  int fin = photo->len / 2 - 1;
  while (debut < fin) {
    uint16_t pixel = pixels[debut];
    pixels[debut] = pixels[fin];
    pixels[fin] = pixel;
    debut++;
    fin--;
  }
}

// Transforme la photo en noir et blanc : chaque pixel prend la même valeur
// en rouge, vert et bleu (sa luminosité). On reste au format RGB565.
void mettreEnNoirEtBlanc(camera_fb_t* photo) {
  int nbPixels = photo->len / 2;
  for (int p = 0; p < nbPixels; p++) {
    uint16_t pixel = (photo->buf[2 * p] << 8) | photo->buf[2 * p + 1];
    int rouge = ((pixel >> 11) & 0x1F) << 3;
    int vert  = ((pixel >> 5) & 0x3F) << 2;
    int bleu  = (pixel & 0x1F) << 3;
    // Luminosité perçue par l'œil : le vert compte le plus
    int gris = (rouge * 30 + vert * 59 + bleu * 11) / 100;
    pixel = ((gris >> 3) << 11) | ((gris >> 2) << 5) | (gris >> 3);
    photo->buf[2 * p] = pixel >> 8;
    photo->buf[2 * p + 1] = pixel & 0xFF;
  }
}

// Corrige la teinte de la photo (méthode du « monde gris ») :
// en moyenne, une photo contient autant de rouge, de vert et de bleu.
// Si le rouge et le bleu dominent (image rose), on les baisse et on remonte
// le vert, jusqu'à ce que les 3 moyennes soient égales.
// Ça s'adapte tout seul à l'éclairage (soleil, lampe…).
void corrigerCouleurs(camera_fb_t* photo) {
  if (NOIR_ET_BLANC) {
    mettreEnNoirEtBlanc(photo);
    return;
  }
  if (!CORRIGER_COULEURS) {
    return;
  }
  int nbPixels = photo->len / 2;

  // 1. Moyenne de chaque couleur (sur 0-255)
  long sommeRouge = 0, sommeVert = 0, sommeBleu = 0;
  for (int p = 0; p < nbPixels; p++) {
    uint16_t pixel = (photo->buf[2 * p] << 8) | photo->buf[2 * p + 1];
    sommeRouge += ((pixel >> 11) & 0x1F) << 3;
    sommeVert  += ((pixel >> 5) & 0x3F) << 2;
    sommeBleu  += (pixel & 0x1F) << 3;
  }
  long moyenneRouge = max(1L, sommeRouge / nbPixels);
  long moyenneVert  = max(1L, sommeVert / nbPixels);
  long moyenneBleu  = max(1L, sommeBleu / nbPixels);
  long gris = (moyenneRouge + moyenneVert + moyenneBleu) / 3;

  // 2. « Gain » de chaque couleur, x256 pour calculer en nombres entiers
  //    (256 = inchangé, 128 = divisé par 2). Limité entre x0,5 et x2.
  long gainRouge = constrain(gris * 256 / moyenneRouge, 128L, 512L);
  long gainVert  = constrain(gris * 256 / moyenneVert, 128L, 512L);
  long gainBleu  = constrain(gris * 256 / moyenneBleu, 128L, 512L);

  // 3. Appliquer les gains à chaque pixel
  for (int p = 0; p < nbPixels; p++) {
    uint16_t pixel = (photo->buf[2 * p] << 8) | photo->buf[2 * p + 1];
    long rouge = min(255L, ((((pixel >> 11) & 0x1F) << 3) * gainRouge) >> 8);
    long vert  = min(255L, ((((pixel >> 5) & 0x3F) << 2) * gainVert) >> 8);
    long bleu  = min(255L, (((pixel & 0x1F) << 3) * gainBleu) >> 8);
    // Retour au format RGB565 (5 bits rouge, 6 bits vert, 5 bits bleu)
    pixel = ((rouge >> 3) << 11) | ((vert >> 2) << 5) | (bleu >> 3);
    photo->buf[2 * p] = pixel >> 8;
    photo->buf[2 * p + 1] = pixel & 0xFF;
  }
}

// ===================================================================
// Détection de mouvement (même principe que mouvement.py sur le Mac)
// ===================================================================

// Réduit la photo en 80 x 60, en niveaux de gris.
// Chaque petit pixel = moyenne d'un carré de pixels de la vraie photo.
void reduireEnGris(camera_fb_t* photo, uint8_t* petite) {
  int pasX = photo->width / LARGEUR_PETITE;   // 320 / 80 = 4
  int pasY = photo->height / HAUTEUR_PETITE;  // 240 / 60 = 4

  for (int y = 0; y < HAUTEUR_PETITE; y++) {
    for (int x = 0; x < LARGEUR_PETITE; x++) {
      int somme = 0;
      for (int dy = 0; dy < pasY; dy++) {
        for (int dx = 0; dx < pasX; dx++) {
          // En RGB565, un pixel = 2 octets : 5 bits rouge, 6 bits vert, 5 bits bleu
          int i = ((y * pasY + dy) * photo->width + (x * pasX + dx)) * 2;
          uint16_t pixel = (photo->buf[i] << 8) | photo->buf[i + 1];
          int rouge = (pixel >> 11) & 0x1F;
          int vert  = (pixel >> 5) & 0x3F;
          int bleu  = pixel & 0x1F;
          // Chaque couleur ramenée sur 0-255, puis moyenne = luminosité
          somme += ((rouge << 3) + (vert << 2) + (bleu << 3)) / 3;
        }
      }
      petite[y * LARGEUR_PETITE + x] = somme / (pasX * pasY);
    }
  }
}

// Pourcentage de pixels qui ont changé entre l'image précédente et l'actuelle
float pourcentageMouvement() {
  int pixelsChanges = 0;
  for (int i = 0; i < NB_PIXELS; i++) {
    if (abs(imageActuelle[i] - imagePrecedente[i]) > SEUIL_PIXEL) {
      pixelsChanges++;
    }
  }
  return pixelsChanges * 100.0 / NB_PIXELS;
}

// ===================================================================
// Date et heure
// ===================================================================

// Date au format voulu, ex. "%Y-%m-%d_%H-%M-%S" → 2026-11-27_14-03-00
String dateMaintenant(const char* format) {
  struct tm maintenant;
  getLocalTime(&maintenant);
  char texte[40];
  strftime(texte, sizeof(texte), format, &maintenant);
  return String(texte);
}

// Date ISO 8601 avec fuseau, ex. 2026-11-27T14:03:00+01:00 (format de CONTRAT.md)
String dateIso() {
  String date = dateMaintenant("%Y-%m-%dT%H:%M:%S%z");  // ...+0100
  // On ajoute les « : » dans le fuseau : +0100 → +01:00
  return date.substring(0, date.length() - 2) + ":" + date.substring(date.length() - 2);
}

// ===================================================================
// Envoi sur Cloudinary
// ===================================================================

// Envoie le JPEG. En cas de succès, remplit imageUrl et publicId.
bool envoyerCloudinary(uint8_t* jpeg, size_t taille, const String& nom,
                       String& imageUrl, String& publicId) {
  WiFiClientSecure reseau;
  reseau.setCACert(CERTIFICAT_CLOUDINARY);  // chiffré ET vérifié (vrai Cloudinary)
  HTTPClient http;
  String url = String("https://api.cloudinary.com/v1_1/") + CLOUDINARY_CLOUD_NAME + "/image/upload";
  if (!http.begin(reseau, url)) {
    return false;
  }

  // Formulaire « multipart » (comme un formulaire web avec un fichier) :
  // les champs texte, puis la photo, séparés par une « limite ».
  const char* limite = "----trackgarden";
  String debut =
      String("--") + limite + "\r\n"
      "Content-Disposition: form-data; name=\"upload_preset\"\r\n\r\n" + CLOUDINARY_PRESET + "\r\n"
      "--" + limite + "\r\n"
      "Content-Disposition: form-data; name=\"folder\"\r\n\r\n" + CLOUDINARY_DOSSIER + "\r\n"
      "--" + limite + "\r\n"
      "Content-Disposition: form-data; name=\"public_id\"\r\n\r\n" + nom + "\r\n"
      "--" + limite + "\r\n"
      "Content-Disposition: form-data; name=\"file\"; filename=\"" + nom + ".jpg\"\r\n"
      "Content-Type: image/jpeg\r\n\r\n";
  String fin = String("\r\n--") + limite + "--\r\n";

  // On assemble début + photo + fin dans un seul bloc de mémoire (PSRAM)
  size_t tailleTotale = debut.length() + taille + fin.length();
  uint8_t* corps = (uint8_t*) ps_malloc(tailleTotale);
  if (!corps) {
    http.end();
    return false;
  }
  memcpy(corps, debut.c_str(), debut.length());
  memcpy(corps + debut.length(), jpeg, taille);
  memcpy(corps + debut.length() + taille, fin.c_str(), fin.length());

  http.addHeader("Content-Type", String("multipart/form-data; boundary=") + limite);
  int code = http.POST(corps, tailleTotale);
  free(corps);
  String reponse = http.getString();
  http.end();

  if (code != 200) {
    Serial.printf("   -> Cloudinary ÉCHEC (code %d) : %s\n", code, reponse.c_str());
    return false;
  }

  // Cloudinary répond en JSON : on récupère l'URL et l'identifiant de la photo
  JsonDocument json;
  if (deserializeJson(json, reponse)) {
    return false;
  }
  imageUrl = json["secure_url"].as<String>();
  publicId = json["public_id"].as<String>();
  return true;
}

// ===================================================================
// MQTT
// ===================================================================

// Un seul essai (sans bloquer) : on retentera à la prochaine capture.
bool connecterMqtt() {
  if (mqtt.connected()) {
    return true;
  }
  // Chaque client doit avoir un identifiant unique sur le broker
  String identifiant = "trackgarden-esp32-" + String(random(0xffff), HEX);
  // Dernière volonté (LWT) : si le piège coupe sans prévenir (courant, Wi-Fi),
  // le broker publie lui-même « offline » sur le topic d'état (QoS 1, retenu).
  if (mqtt.connect(identifiant.c_str(), MQTT_UTILISATEUR, MQTT_MOT_DE_PASSE,
                   MQTT_TOPIC_ETAT, 1, true, "offline")) {
    Serial.println("MQTT : connecté au broker.");
    // « online » retenu : l'API le reçoit même si elle s'abonne plus tard
    mqtt.publish(MQTT_TOPIC_ETAT, "online", true);
    Serial.printf("MQTT : état « online » publié sur « %s ».\n", MQTT_TOPIC_ETAT);
    return true;
  }
  // 5 = non autorisé (mauvais utilisateur ou mot de passe)
  Serial.printf("MQTT : connexion refusée (code %d).\n", mqtt.state());
  return false;
}

// Publie la capture au format de CONTRAT.md (noms du modèle Photo de l'API)
void publierCapture(const String& imageUrl, const String& publicId, const String& date) {
  // Miniature : Cloudinary redimensionne à la volée (w_300 = 300 px de large)
  String miniatureUrl = imageUrl;
  miniatureUrl.replace("/upload/", "/upload/w_300/");

  JsonDocument message;
  message["speciesSlug"] = nullptr;   // null : espèce à identifier dans l'appli
  message["confidence"] = 0;          // pas d'IA sur l'ESP32
  message["imageUrl"] = imageUrl;
  message["thumbnailUrl"] = miniatureUrl;
  message["cloudinaryPublicId"] = publicId;
  message["takenAt"] = date;
  message["sensorId"] = SENSOR_ID;

  String texte;
  serializeJson(message, texte);

  if (connecterMqtt() && mqtt.publish(MQTT_TOPIC, texte.c_str())) {
    Serial.printf("   -> MQTT OK : capture publiée sur « %s ».\n", MQTT_TOPIC);
  } else {
    Serial.println("   -> MQTT ÉCHEC : capture non publiée.");
  }
}

// ===================================================================
// Capture complète : photo → Cloudinary → MQTT
// ===================================================================

void capturer(camera_fb_t* photo) {
  // 1. Remise à l'endroit, correction de la teinte, puis image brute → JPEG (qualité 80 sur 100)
  retournerImage(photo);
  corrigerCouleurs(photo);
  uint8_t* jpeg = nullptr;
  size_t taille = 0;
  if (!frame2jpg(photo, 80, &jpeg, &taille)) {
    Serial.println("   -> conversion JPEG impossible.");
    return;
  }

  // 2. Nom du fichier (comme sur le Mac) et date de la prise
  // + une partie aléatoire : les photos sont publiques sur Cloudinary, il ne
  // faut pas qu'on puisse deviner leur adresse à partir de la date.
  String nom = dateMaintenant("%Y-%m-%d_%H-%M-%S") + "_" +
               String(esp_random(), HEX) + String(esp_random(), HEX);
  String date = dateIso();

  // 3. Envoi sur Cloudinary
  String imageUrl, publicId;
  bool envoye = envoyerCloudinary(jpeg, taille, nom, imageUrl, publicId);
  free(jpeg);  // libérer le JPEG fabriqué par l'ESP32
  if (!envoye) {
    return;
  }
  Serial.println("   -> Cloudinary OK : " + imageUrl);

  // 4. Message sur le broker
  publierCapture(imageUrl, publicId, date);
}

// ===================================================================
// Page /photo : voir ce que filme la caméra, pour bien la placer
// ===================================================================

void envoyerPhotoVisee() {
  camera_fb_t* photo = esp_camera_fb_get();
  if (!photo) {
    serveur.send(500, "text/plain", "Pas d'image");
    return;
  }
  retournerImage(photo);
  corrigerCouleurs(photo);
  uint8_t* jpeg = nullptr;
  size_t taille = 0;
  bool converti = frame2jpg(photo, 80, &jpeg, &taille);
  esp_camera_fb_return(photo);
  if (!converti) {
    serveur.send(500, "text/plain", "Conversion impossible");
    return;
  }
  serveur.send_P(200, "image/jpeg", (const char*) jpeg, taille);
  free(jpeg);
}

// ===================================================================

void setup() {
  Serial.begin(115200);

  // 1. Caméra
  if (!demarrerCamera()) {
    Serial.println("ERREUR : caméra introuvable (vérifie la nappe de la caméra).");
    return;
  }
  Serial.println("Caméra OK");

  // 2. Wi-Fi
  WiFi.begin(WIFI_NOM, WIFI_MOT_DE_PASSE);
  WiFi.setSleep(false);
  Serial.print("Connexion au Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println(" OK");

  // 3. Heure par Internet (NTP), fuseau de Paris (heure d'été comprise)
  configTzTime("CET-1CEST,M3.5.0,M10.5.0/3", "pool.ntp.org", "time.google.com");
  struct tm maintenant;
  if (getLocalTime(&maintenant, 10000)) {
    Serial.println("Heure : " + dateIso());
  } else {
    Serial.println("Heure introuvable : les dates seront fausses.");
  }

  // 4. MQTT, chiffré ET vérifié (vrai broker). L'heure doit être connue
  //    avant : l'ESP32 vérifie aussi que le certificat n'est pas expiré.
  reseauMqtt.setCACert(CERTIFICAT_BROKER);
  mqtt.setServer(MQTT_HOTE, MQTT_PORT);
  mqtt.setBufferSize(1024);  // un message de capture dépasse la taille par défaut (256 octets)
  connecterMqtt();

  // 5. Page pour viser
  serveur.on("/photo", HTTP_GET, envoyerPhotoVisee);
  serveur.begin();
  Serial.print("Pour viser : http://");
  Serial.print(WiFi.localIP());
  Serial.println("/photo");

  Serial.printf("Piège prêt (topic « %s »), en attente de mouvement...\n", MQTT_TOPIC);
}

void loop() {
  serveur.handleClient();  // répond à la page /photo
  mqtt.loop();             // garde la connexion au broker active

  // Rester connecté en permanence, pour que l'état « online » soit juste
  static unsigned long dernierEssai = 0;
  if (!mqtt.connected() && millis() - dernierEssai > DELAI_RECONNEXION) {
    dernierEssai = millis();
    connecterMqtt();
  }

  camera_fb_t* photo = esp_camera_fb_get();
  if (!photo) {
    return;
  }

  // Comparer la nouvelle image à la précédente
  reduireEnGris(photo, imageActuelle);
  float pourcentage = premiereImage ? 0 : pourcentageMouvement();
  memcpy(imagePrecedente, imageActuelle, NB_PIXELS);
  premiereImage = false;

  // Mouvement confirmé seulement s'il dure plusieurs images d'affilée
  if (pourcentage > SEUIL_MOUVEMENT) {
    imagesAvecMouvement++;
  } else {
    imagesAvecMouvement = 0;
  }

  bool enRoute = millis() > MISE_EN_ROUTE;
  bool enPause = derniereCapture != 0 && millis() - derniereCapture < DELAI_CAPTURES;

  if (enRoute && !enPause && imagesAvecMouvement >= IMAGES_CONFIRMATION) {
    Serial.printf("Mouvement détecté (%.1f %% des pixels) : capture !\n", pourcentage);
    capturer(photo);
    derniereCapture = millis();
    imagesAvecMouvement = 0;
  }

  esp_camera_fb_return(photo);  // libérer la mémoire pour l'image suivante
}
