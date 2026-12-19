"""Paramètres du site D1 Futsal : chemins, listes fermées, constantes."""
from pathlib import Path

DATA_DIR = Path(__file__).parent          # fichiers xlsx à la racine du dépôt
FICHIER_BUTS = DATA_DIR / "But_D1_26_27.xlsx"
FICHIER_PASSES = DATA_DIR / "PasseD_26_27.xlsx"
FICHIER_FICHES = DATA_DIR / "D1_Fiches_Clubs_Joueurs_26_27.xlsx"

SAISON = "2026-2027"
NB_CLUBS = 12
DUREE_MATCH = 40          # 2 x 20 min
POINTS = {"V": 3, "N": 1, "D": 0}
# Matchs perdus par pénalité (décision FFF) : saisis dans l'onglet PENALITES du fichier buts.
# Seul le classement change (3-0 pour l'adversaire, -1 point) : les buts et les stats restent ceux du terrain.
ONGLET_PENALITES = "PENALITES"
POINTS_PENALITE = -1

# Liste fermée des origines de but (identique à la liste déroulante du fichier buts)
ORIGINES = ["attaque placée", "attaque rapide", "transition off", "corner", "touche off",
            "touche def", "coup franc", "jet franc", "power play", "penalty", "csc"]
# Regroupements pour les tableaux
GROUPES_ORIGINE = {
    "attaque placée": "Attaque placée", "attaque rapide": "Attaque rapide",
    "transition off": "Transition off", "corner": "CPA", "touche off": "CPA",
    "touche def": "CPA", "coup franc": "CPA", "jet franc": "CPA",
    "power play": "Power play", "penalty": "Penalty", "csc": "CSC",
}
CSC = "CSC"
SANS_PASSE = "x"
TRANCHES = list(range(0, DUREE_MATCH + 1, 5))   # 0,5,...,40

# Affichage des clubs (remplacé par les fiches si nom_affiche est rempli)
NOMS_CLUBS = {"ACASA": "Paris Acasa", "ARTISTES": "Artistes", "AVION": "Avion", "GARGES": "Garges",
              "GOAL": "Goal FC", "LAVAL": "Laval", "MTP": "Montpellier", "NANTES": "Nantes",
              "NICE": "Nice", "SPORTING": "Sporting", "TOULON": "Toulon", "TOULOUSE": "Toulouse"}
ABREV_CLUBS = {"ACASA": "ACA", "ARTISTES": "ART", "AVION": "AVI", "GARGES": "GAR", "GOAL": "GOA",
               "LAVAL": "LAV", "MTP": "MTP", "NANTES": "NAN", "NICE": "NIC", "SPORTING": "SCP",
               "TOULON": "TLN", "TOULOUSE": "UJS"}
ASSETS_DIR = Path(__file__).parent / "assets"
FICHIER_TEXTES = DATA_DIR / "textes_journee.xlsx"
NB_PLAYOFFS = 4       # qualifiés pour les play-offs

# Grammaire des noms de clubs dans les textes : (forme avec article, pluriel ?)
ARTICLES_CLUBS = {"SPORTING": ("le Sporting", False), "ARTISTES": ("les Artistes", True)}
NB_DESCENTE = 2        # relégués en D2


# Noms partiels déjà vérifiés par Victor : (nom saisi, club). Rattachés sans alerte.
RATTACHEMENTS_CONFIRMES = {
    ("JULES CASAMAYOU DIT BOUCAU", "ARTISTES"),
    ("FRANCIS LOKOKA KOLOMONI", "SPORTING"),
}

# Orthographes différentes d'un même joueur, confirmées par Victor : (nom saisi, club) -> id de la fiche.
# Ajouter une ligne ici quand la page contrôle signale un joueur « absent des fiches » qui existe déjà sous un autre nom.
ALIAS_JOUEURS = {
    ("JHONATAN PEREIRA DE OLIVEIRA", "MTP"): "johnatan-pereira-de-oliveira",      # RUAS
    ("RENATO PAES LEME BAPTISTA J", "NANTES"): "renatinho",                      # RENATINHO
}

# Corrections d'orthographe des nationalités saisies dans les fiches (appliquées à l'affichage)
NATIONALITES = {"Française": "Français", "Turque": "Turc", "Vénézuéla": "Vénézuélien", "Venezuela": "Vénézuélien",
                "Cap Verdien": "Cap-Verdien", "Cap-verdien": "Cap-Verdien"}
