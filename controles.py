"""
Contrôles de cohérence des données D1 Futsal.
BLOQUANT : la publication est refusée tant que ce n'est pas corrigé.
ALERTE   : publication possible, mais à vérifier.
Chaque anomalie indique le fichier, l'onglet et la ligne Excel quand c'est possible.
"""
from __future__ import annotations
from dataclasses import dataclass
import difflib

import pandas as pd

import config as C

BLOQUANT, ALERTE = "BLOQUANT", "ALERTE"
CLE = ["journee", "equipe_domicile", "equipe_exterieure", "score_dom_apres", "score_ext_apres"]
NUM = ["journee", "periode", "minute", "score_dom_avant", "score_ext_avant", "score_dom_apres", "score_ext_apres"]


@dataclass
class Anomalie:
    niveau: str
    source: str
    message: str

    def __str__(self):
        return f"[{self.niveau}] {self.source} : {self.message}"


def _ou(r) -> str:
    """Localisation lisible d'une ligne : 'BUT D1 l.28 · J1 TOULON-GARGES 28''."""
    return (f"{r['_onglet']} l.{r['_ligne_excel']} · J{r['journee']} "
            f"{r['equipe_domicile']}-{r['equipe_exterieure']} {r['minute']}'")


def _num(df: pd.DataFrame, src: str, out: list) -> pd.DataFrame:
    df = df.copy()
    for c in NUM:
        v = pd.to_numeric(df[c], errors="coerce")
        for _, r in df[v.isna()].iterrows():
            out.append(Anomalie(BLOQUANT, src, f"{_ou(r)} : '{c}' vide ou non numérique."))
        df[c] = v
    return df


# ----------------------------------------------------------------- buts
def controle_buts(g: pd.DataFrame, clubs: pd.DataFrame) -> list[Anomalie]:
    out = []
    src = "buts"
    if "origine_but" not in g:      # les origines viennent des onglets clubs (voir data.lire_buts)
        out.append(Anomalie(BLOQUANT, src, "Aucun onglet club avec une colonne 'origine_but' : origines des buts introuvables. "
                            "Ce n'est sans doute pas la version de référence du fichier."))
        g = g.assign(origine_but=pd.NA)
    g = _num(g, src, out)
    clubs = _num(clubs, src, out)

    for _, r in g.iterrows():
        loc = _ou(r)
        if pd.isna(r.joueur):
            out.append(Anomalie(BLOQUANT, src, f"{loc} : buteur vide."))
        if r.equipe_marque not in (r.equipe_domicile, r.equipe_exterieure):
            out.append(Anomalie(BLOQUANT, src, f"{loc} : equipe_marque ne joue pas ce match."))
        if {r.equipe_marque, r.equipe_encaisse} != {r.equipe_domicile, r.equipe_exterieure}:
            out.append(Anomalie(BLOQUANT, src, f"{loc} : equipe_encaisse incohérente."))
        dom = r.equipe_marque == r.equipe_domicile
        attendu = (r.score_dom_avant + dom, r.score_ext_avant + (not dom))
        if (r.score_dom_apres, r.score_ext_apres) != attendu:
            out.append(Anomalie(BLOQUANT, src, f"{loc} : score après {r.score_dom_apres}-{r.score_ext_apres}, "
                                f"attendu {attendu[0]}-{attendu[1]}."))
        if not 0 <= r.minute <= C.DUREE_MATCH:
            out.append(Anomalie(BLOQUANT, src, f"{loc} : minute hors match."))
        elif (r.minute <= 20) != (r.periode == 1):
            out.append(Anomalie(BLOQUANT, src, f"{loc} : période {r.periode} incohérente avec la minute."))
        if pd.isna(r.origine_but):
            out.append(Anomalie(ALERTE, src, f"{loc} : origine du but manquante (but absent des onglets clubs, ou case origine vide)."))
        elif r.origine_but not in C.ORIGINES:
            out.append(Anomalie(BLOQUANT, src, f"{loc} : origine '{r.origine_but}' hors liste."))

    # enchaînement des scores dans chaque match
    for (j, d, e), m in g.groupby(["journee", "equipe_domicile", "equipe_exterieure"]):
        prev = (0, 0)
        for _, r in m.sort_values(["score_dom_apres", "score_ext_apres", "minute"]).iterrows():
            if (r.score_dom_avant, r.score_ext_avant) != prev:
                out.append(Anomalie(BLOQUANT, src, f"{_ou(r)} : score avant {r.score_dom_avant}-{r.score_ext_avant}, "
                                    f"le but précédent menait à {prev[0]}-{prev[1]}."))
            prev = (r.score_dom_apres, r.score_ext_apres)
        if m.sort_values("minute").minute.tolist() != m.sort_values(["score_dom_apres", "score_ext_apres"]).minute.tolist() \
                and m.minute.duplicated().sum() == 0:
            out.append(Anomalie(BLOQUANT, src, f"J{j} {d}-{e} : minutes et scores pas dans le même ordre."))

    # doublons
    for _, r in g[g.duplicated(subset=CLE, keep=False)].iterrows():
        out.append(Anomalie(BLOQUANT, src, f"{_ou(r)} : but en double."))

    # global vs onglets clubs (seulement si des onglets clubs sont fournis)
    if clubs.empty:
        return out
    # Le global donne la liste des buts et les buteurs, les onglets clubs donnent les origines : tout écart est signalé.
    cle = lambda d: d[CLE].astype("string").agg("|".join, axis=1)
    g = g.assign(_k=cle(g)); clubs = clubs.assign(_k=cle(clubs))
    for _, m in clubs[clubs.duplicated("_k", keep=False)].groupby("_k"):
        if m.origine_but.nunique(dropna=False) > 1:
            out.append(Anomalie(ALERTE, src, f"{_ou(m.iloc[0])} : même but saisi plusieurs fois dans les onglets clubs avec des origines différentes "
                                f"({', '.join(str(x) for x in m.origine_but.unique())}). La première est utilisée."))
    clubs = clubs.drop_duplicates("_k")
    connus = set(g._k)
    for _, r in clubs[~clubs._k.isin(connus)].iterrows():
        out.append(Anomalie(ALERTE, src, f"{_ou(r)} : but de {r.joueur} présent dans l'onglet club mais absent de l'onglet global. Il n'est pas compté sur le site."))
    buteur_club = clubs.set_index("_k").joueur
    for _, r in g[g._k.isin(buteur_club.index)].iterrows():
        autre = buteur_club[r._k]
        if pd.notna(autre) and pd.notna(r.joueur) and str(autre).upper() != str(r.joueur).upper():
            out.append(Anomalie(ALERTE, src, f"{_ou(r)} : buteur différent entre l'onglet global ({r.joueur}) et l'onglet club ({autre}). "
                                f"Le site affiche celui de l'onglet global : corriger le fichier."))
    return out


# ----------------------------------------------------------------- passes
def controle_passes(pg: pd.DataFrame, pc: pd.DataFrame, bg: pd.DataFrame) -> list[Anomalie]:
    out = []
    src = "passes"
    source = pg.attrs.get("source")
    pg = _num(pg, src, out); pc = _num(pc, src, out)
    pg.attrs["source"] = source
    bg = bg.copy()
    for c in NUM:
        bg[c] = pd.to_numeric(bg[c], errors="coerce")
    if len(pg) != len(bg):
        out.append(Anomalie(BLOQUANT, src, f"{len(pg)} lignes de passes pour {len(bg)} buts : il faut une ligne par but dans les onglets clubs ('x' si pas de passeur)."))
    buts = {}                       # but par clé (dictionnaire : recherche instantanée)
    for row in bg.to_dict("records"):
        buts.setdefault(tuple(row[c] for c in CLE), row)
    vus = set()
    for _, r in pg.iterrows():
        loc = _ou(r)
        k = tuple(r[c] for c in CLE)
        if pd.isna(r.joueur):
            out.append(Anomalie(BLOQUANT, src, f"{loc} : case passeur vide (mettre 'x' si pas de passeur)."))
        if k in vus:
            out.append(Anomalie(BLOQUANT, src, f"{loc} : passe en double pour ce but."))
        vus.add(k)
        if k not in buts:
            out.append(Anomalie(BLOQUANT, src, f"{loc} : aucun but correspondant dans le fichier buts."))
            continue
        but = buts[k]
        if but["equipe_marque"] != r.equipe_marque or but["minute"] != r.minute or but["periode"] != r.periode:
            out.append(Anomalie(BLOQUANT, src, f"{loc} : équipe, minute ou période différente du but correspondant."))
        pj = str(r.joueur).upper()
        if pj == str(but["joueur"]).upper():
            out.append(Anomalie(BLOQUANT, src, f"{loc} : le passeur est aussi le buteur."))
        if str(but["joueur"]).upper() == C.CSC and pj != C.SANS_PASSE.upper():
            out.append(Anomalie(BLOQUANT, src, f"{loc} : passeur sur un CSC."))
    for k in set(map(tuple, bg[CLE].values.tolist())) - vus:
        out.append(Anomalie(BLOQUANT, src, f"But sans ligne de passe : J{k[0]} {k[1]}-{k[2]} ({k[3]}-{k[4]})."))
    # Les passeurs viennent UNIQUEMENT des onglets clubs : l'onglet global n'est ni lu ni comparé.
    if pg.attrs.get("source") != "clubs":
        out.append(Anomalie(BLOQUANT, src, "Aucun onglet club lisible dans le fichier passes."))
    return out
    cle = lambda d: d[CLE].astype("string").agg("|".join, axis=1)
    pg = pg.assign(_k=cle(pg)).drop_duplicates("_k"); pc = pc.assign(_k=cle(pc)).drop_duplicates("_k")
    for _, r in pc[~pc._k.isin(set(pg._k))].iterrows():
        out.append(Anomalie(ALERTE, src, f"{_ou(r)} : ligne présente dans l'onglet global mais absente des onglets clubs."))
    manque = pg[~pg._k.isin(set(pc._k))]
    if len(manque):                 # l'onglet global ne sert pas au site : une seule alerte, pas une par ligne
        js = ", ".join(f"J{int(j)}" for j in sorted(pd.to_numeric(manque.journee, errors="coerce").dropna().unique()))
        out.append(Anomalie(ALERTE, src, f"Onglet global des passes pas à jour : {len(manque)} passe(s) des onglets clubs n'y sont pas ({js}). "
                            f"Le site ne s'en sert pas : le compléter ou le vider."))
    passeur_global = pc.set_index("_k").joueur
    for _, r in pg[pg._k.isin(passeur_global.index)].iterrows():
        autre = passeur_global[r._k]
        if pd.notna(autre) and pd.notna(r.joueur) and str(autre).upper() != str(r.joueur).upper():
            out.append(Anomalie(ALERTE, src, f"{_ou(r)} : passeur différent entre l'onglet club ({r.joueur}) et l'onglet global ({autre}). "
                                f"Le site affiche celui de l'onglet club : corriger l'onglet global."))
    return out


# ----------------------------------------------------------------- fiches
def controle_fiches(clubs: pd.DataFrame, joueurs: pd.DataFrame, compos: pd.DataFrame) -> list[Anomalie]:
    out = []
    src = "fiches"
    for _, r in clubs.iterrows():
        if not r.get("nom_officiel"):
            out.append(Anomalie(BLOQUANT, src, f"{r.club_court} : nom_officiel vide."))
    for i in joueurs[joueurs.id_joueur.duplicated(keep=False)].id_joueur.unique():
        d = joueurs[joueurs.id_joueur == i]
        out.append(Anomalie(BLOQUANT, src, f"id_joueur '{i}' utilisé plusieurs fois : "
                            + ", ".join(f"{a} l.{b}" for a, b in zip(d.club_court, d._ligne_excel))))
    for n in joueurs[joueurs.nom_base.duplicated(keep=False)].nom_base.unique():
        out.append(Anomalie(BLOQUANT, src, f"{n} présent dans plusieurs fiches clubs : "
                            + ", ".join(joueurs[joueurs.nom_base == n].club_court)))
    ids = set(joueurs.id_joueur)
    for _, r in compos[compos.id_joueur.notna()].iterrows():
        if r.id_joueur not in ids:
            out.append(Anomalie(BLOQUANT, src, f"Compo {r.club_court} {r.poste_terrain} : id '{r.id_joueur}' inconnu."))
    gk = joueurs.groupby("club_court").gardien.apply(lambda s: (s.str.lower() == "oui").sum())
    for c in clubs.club_court:
        if gk.get(c, 0) == 0:
            out.append(Anomalie(ALERTE, src, f"{c} : aucun gardien renseigné."))
    return out


# ----------------------------------------------------------------- après assemblage
def controle_calendrier(matchs: pd.DataFrame, nb_clubs: int) -> list[Anomalie]:
    out = []
    attendu = nb_clubs // 2
    for j, m in matchs.groupby("journee"):
        if len(m) < attendu:
            out.append(Anomalie(ALERTE, "calendrier", f"J{j} : {len(m)} matchs trouvés sur {attendu}. "
                                "Un match 0-0 n'apparaît dans aucun fichier : le classement serait faux."))
        presents = list(m.dom) + list(m.ext)
        for c in set(x for x in presents if presents.count(x) > 1):
            out.append(Anomalie(BLOQUANT, "calendrier", f"J{j} : {c} joue plusieurs matchs."))
    return out


def controle_joueurs(b: pd.DataFrame) -> list[Anomalie]:
    out = []
    lignes = pd.concat([
        b[b.id_buteur.notna()][["id_buteur", "club_marque", "joueur"]].rename(columns={"id_buteur": "id"}),
        b[b.id_passeur.notna()][["id_passeur", "club_marque", "passeur_brut"]].rename(columns={"id_passeur": "id", "passeur_brut": "joueur"}),
    ])
    for i, d in lignes.groupby("id"):
        if d.club_marque.nunique() > 1:
            out.append(Anomalie(BLOQUANT, "joueurs", f"{d.joueur.iloc[0]} apparaît pour plusieurs clubs "
                                f"({', '.join(sorted(d.club_marque.unique()))}) : CSC mal saisi ou transfert à déclarer dans les fiches."))
    noms = sorted(set(lignes.joueur.str.upper()))
    id_de = lignes.assign(n=lignes.joueur.str.upper()).groupby("n").id.agg(set).to_dict()
    for i, a in enumerate(noms):
        for c in noms[i + 1:]:
            if id_de.get(a, set()) & id_de.get(c, set()):   # déjà rattachés au même joueur (accent, tiret, surnom)
                continue
            if difflib.SequenceMatcher(None, a, c).ratio() > 0.85:
                out.append(Anomalie(ALERTE, "joueurs", f"Noms très proches : '{a}' / '{c}' (même joueur ?)."))
    return out


def controle_temps_jeu(tj) -> list[str]:
    """Temps de jeu du JSON (secondes) : 1re MT + 2e MT = total, rien au-delà de 20:00 par MT,
    pas plus d'un gardien, et 5 joueurs au maximum sur le terrain (power play compris)."""
    if not tj or not tj.get("joueurs"):
        return []
    out, MT = [], 1200
    for p in tj["joueurs"]:
        m1, m2, t = (float(p.get(k) or 0) for k in ("mt1", "mt2", "total"))
        if abs(m1 + m2 - t) > 1:
            out.append(f"{p['nom']} : {m1:.0f} s + {m2:.0f} s ≠ total {t:.0f} s")
        if m1 > MT + 1 or m2 > MT + 1 or min(m1, m2) < 0:
            out.append(f"{p['nom']} : temps de mi-temps hors 0-20:00")
    for k in ("mt1", "mt2"):
        gk = sum(float(p.get(k) or 0) for p in tj["joueurs"] if p.get("gardien"))
        ch = sum(float(p.get(k) or 0) for p in tj["joueurs"] if not p.get("gardien"))
        if gk > MT + 1:
            out.append(f"{k} : gardiens {gk:.0f} s, plus de 20:00")
        if gk + ch > 5 * MT + 5:      # 5 joueurs sur le terrain au maximum (power play compris)
            out.append(f"{k} : {gk + ch:.0f} s joués au total, plus de 5 x 20:00")
    return out
