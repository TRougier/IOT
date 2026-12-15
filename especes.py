"""
Liste des espèces de TrackGarden : SEUL endroit où elles sont définies.

L'identifiant (la clé du dictionnaire) est exactement le slug de l'API
(champ `speciesSlug`) : la liste vient de l'API du collègue.
→ Ne pas le modifier sans prévenir le développeur de l'API / de l'appli.

La phrase est en anglais car CLIP a été entraîné sur des légendes en anglais.
La rareté est une PROPOSITION, à valider avec le collègue (elle sert à l'ESP32).
"""

ESPECES = {
    # slug de l'API  : (rareté,      phrase donnée à CLIP)
    "chat":           ("commun",     "a photo of a cat"),
    "merle":          ("commun",     "a photo of a blackbird"),
    "mesange":        ("commun",     "a photo of a great tit bird"),
    "rouge-gorge":    ("commun",     "a photo of a robin"),
    "moineau":        ("commun",     "a photo of a house sparrow"),
    "pie":            ("commun",     "a photo of a magpie"),
    "pigeon-ramier":  ("commun",     "a photo of a wood pigeon"),
    "tourterelle":    ("commun",     "a photo of a collared dove"),
    "ecureuil":       ("rare",       "a photo of a squirrel"),
    "herisson":       ("rare",       "a photo of a hedgehog"),
    "lapin":          ("rare",       "a photo of a rabbit"),
    "mulot":          ("rare",       "a photo of a field mouse"),
    "geai":           ("rare",       "a photo of a Eurasian jay bird"),
    "pic-vert":       ("rare",       "a photo of a green woodpecker"),
    "canard":         ("rare",       "a photo of a duck"),
    "grenouille":     ("rare",       "a photo of a frog"),
    "lezard":         ("rare",       "a photo of a lizard"),
    "renard":         ("legendaire", "a photo of a fox"),
    "fouine":         ("legendaire", "a photo of a stone marten"),
    "blaireau":       ("legendaire", "a photo of a badger"),
    "chevreuil":      ("legendaire", "a photo of a roe deer"),
    "chouette":       ("legendaire", "a photo of an owl"),
    "tortue":         ("legendaire", "a photo of a tortoise"),
}

# Étiquette « attrape-tout » pour un animal qui n'est pas dans notre liste
# (chien, vache…) : la photo est jetée, ce n'est pas un animal de la collection.
# Sans elle, CLIP classait par exemple un perroquet comme « personne ».
AUTRE_ANIMAL = "a photo of an animal"

# Étiquettes « à ignorer » : si CLIP pense voir ça, la photo est jetée.
# Les personnes ne sont jamais gardées (vie privée).
A_IGNORER = {
    "personne":   "a photo of a person",
    "piece_vide": "a photo of an empty room",
    "rien":       "a blurry photo of a plain background",
}


def rarete(espece):
    """Rareté d'une espèce (« commun », « rare », « legendaire »), ou None si inconnue."""
    return ESPECES[espece][0] if espece in ESPECES else None


if __name__ == "__main__":
    # « python especes.py » affiche la liste en JSON, à donner au dev de l'appli.
    import json

    liste = [{"id": id_espece, "rarete": rarete} for id_espece, (rarete, _) in ESPECES.items()]
    print(json.dumps(liste, ensure_ascii=False, indent=2))
