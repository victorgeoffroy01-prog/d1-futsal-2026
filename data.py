"""
Couche données du site D1 Futsal.
Lit les 3 fichiers sources (buts, passes, fiches clubs), normalise, relie les joueurs
par id_joueur et calcule toutes les stats utilisées par l'appli mobile et le site.

Usage :
    from data import charger
    base = charger()                 # lit, contrôle et prépare tout
    base.anomalies                   # liste des contrôles (voir controles.py)
    base.classement()                # DataFrame du classement
"""
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass, field

import pandas as pd

import config as C
import contexte
import controles

COLS_BUT = ["journee", "equipe_domicile", "equipe_exterieure", "equipe_marque", "equipe_encaisse",
            "periode", "minute", "score_dom_avant", "score_ext_avant", "score_dom_apres",
            "score_ext_apres", "joueur"]
NUM = ["journee", "periode", "minute", "score_dom_avant", "score_ext_avant",
       "score_dom_apres", "score_ext_apres"]
CLE_BUT = ["journee", "equipe_domicile", "equipe_exterieure", "score_dom_apres", "score_ext_apres"]


# ----------------------------------------------------------------- outils
def slug(texte: str) -> str:
    """'Francisco Martínez' -> 'francisco-martinez' (id_joueur et URL)."""
    t = unicodedata.normalize("NFKD", str(texte)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def nettoie(s: pd.Series) -> pd.Series:
    """Supprime espaces en trop (début, fin, doubles) sans toucher au reste."""
    return s.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)


def _cap(mot: str) -> str:
    """'louis-hugo' -> 'Louis-Hugo'."""
    return "-".join(x.capitalize() for x in str(mot).split("-"))


def nom_affiche(nom_base: str, prenom=None, nom=None) -> str:
    """Prénom en minuscules, nom de famille en MAJUSCULES, partout sur le site.
    'FRANCISCO MARTINEZ VILLALBA' -> 'Francisco MARTINEZ VILLALBA' (1er mot = prénom).
    Si les colonnes prenom et nom des fiches sont remplies, elles décident : prénoms composés
    ('Sid Ahmed' BELHAJ) et noms à particule restent justes.
    'SI. SOUMARE' -> 'Si. SOUMARE' ; un seul mot ('LEOZINHO') -> en majuscules."""
    if isinstance(prenom, str) and prenom.strip() and isinstance(nom, str) and nom.strip():
        return " ".join(_cap(m) for m in prenom.split()) + " " + nom.strip().upper()
    mots = str(nom_base).split()
    if len(mots) <= 1:
        return str(nom_base).strip().upper()
    return _cap(mots[0]) + " " + " ".join(mots[1:]).upper()


def noms_en_majuscules(texte: str, joueurs: pd.DataFrame, a_ignorer=()) -> str:
    """Met en MAJUSCULES chaque nom de famille de joueur cité dans un texte
    ('un doublé de Bakkali' -> 'un doublé de BAKKALI', 'Caio Dos Santos' -> 'Caio DOS SANTOS').
    Le nom de famille est la partie en majuscules de nom_affiche ; les noms les plus longs passent d'abord.
    a_ignorer : mots à ne jamais toucher (noms de clubs...)."""
    if not isinstance(texte, str) or not texte:
        return texte
    ignorer = {str(x).lower() for x in a_ignorer}
    familles = set()
    for n in joueurs.nom_affiche.dropna().astype(str):
        mots = n.split()
        fam = " ".join(m for m in (mots[1:] if len(mots) > 1 else mots) if m.isupper())
        if len(fam) >= 3 and fam.lower() not in ignorer:
            familles.add(fam)
    if not familles:
        return texte
    motif = re.compile(r"(?<![\w])(" + "|".join(re.escape(f) for f in sorted(familles, key=len, reverse=True)) + r")(?![\w])", re.IGNORECASE)
    return motif.sub(lambda m: m.group(0).upper(), texte)


def _onglet_global(xl: pd.ExcelFile) -> str:
    return xl.sheet_names[0]


def _lire_table(xl: pd.ExcelFile, onglet: str, ncols: int) -> pd.DataFrame:
    """Lit un onglet dont l'en-tête commence par 'journee' (ligne 1 ou 2)."""
    brut = pd.read_excel(xl, onglet, header=None).iloc[:, :ncols]
    lignes = brut.index[brut[0] == "journee"]
    if len(lignes) == 0:
        raise ValueError(f"Onglet '{onglet}' : en-tête 'journee' introuvable")
    h = lignes[0]
    df = brut.iloc[h + 1:].copy()
    df.columns = [str(c).strip() for c in brut.iloc[h]]
    df = df.dropna(subset=["journee"])
    df["_ligne_excel"] = df.index + 1     # numéro de ligne Excel, pour les messages d'erreur
    df["_onglet"] = onglet.strip()
    return df.reset_index(drop=True)


# ----------------------------------------------------------------- lecture
def _cle_but(df: pd.DataFrame) -> pd.Series:
    """Clé unique d'un but (match + score après le but), identique dans l'onglet global et les onglets clubs."""
    n = lambda c: pd.to_numeric(df[c], errors="coerce").astype("Int64").astype("string")
    return n("journee") + "|" + df.equipe_domicile + "|" + df.equipe_exterieure + "|" + n("score_dom_apres") + "|" + n("score_ext_apres")


def lire_buts(path=C.FICHIER_BUTS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Retourne (onglet global, onglets clubs concaténés).
    La liste des buts (match, minute, score, buteur) vient de l'onglet global.
    L'origine de chaque but vient UNIQUEMENT des onglets clubs, vérifiés par Victor :
    une éventuelle colonne origine_but de l'onglet global est ignorée."""
    xl = pd.ExcelFile(path)
    g = _lire_table(xl, _onglet_global(xl), 12)
    for c in COLS_BUT[:5] + ["joueur"]:
        g[c] = nettoie(g[c])
    morceaux = []
    for onglet in xl.sheet_names[1:]:
        try:
            t = _lire_table(xl, onglet, 13)
        except ValueError:          # onglet sans tableau de buts (notes, modèle...)
            continue
        if "origine_but" in t and all(c in t for c in COLS_BUT):
            morceaux.append(t)
    if not morceaux:                # pas d'onglets clubs : le contrôle bloque la publication
        return g, g.iloc[0:0]
    c = pd.concat(morceaux, ignore_index=True)
    for col in COLS_BUT[:5] + ["joueur"]:
        c[col] = nettoie(c[col])
    c["origine_but"] = nettoie(c["origine_but"]).str.lower()
    origines = c.assign(_k=_cle_but(c)).dropna(subset=["_k", "origine_but"]).drop_duplicates("_k").set_index("_k").origine_but
    g["origine_but"] = _cle_but(g).map(origines).astype("string")
    return g, c


def lire_passes(path=C.FICHIER_PASSES) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Retourne (passes des onglets clubs, tableau vide).
    Les passeurs viennent UNIQUEMENT des onglets clubs, vérifiés par Victor (comme les origines des buts).
    L'onglet global (plusieurs équipes) est ignoré : ni lu, ni comparé.
    Le 2e élément reste vide pour garder la même signature."""
    xl = pd.ExcelFile(path)
    clubs = []
    for onglet in xl.sheet_names:
        try:
            t = _lire_table(xl, onglet, 12)
        except Exception:           # onglet vide ou sans tableau (notes, modèle...)
            continue
        if t.empty or "joueur" not in t or not all(c in t for c in COLS_BUT[:11]):
            continue
        for c in COLS_BUT[:5] + ["joueur"]:
            t[c] = nettoie(t[c])
        if t.equipe_marque.nunique() > 1:       # plusieurs équipes : onglet global, ignoré
            continue
        clubs.append(t)
    if not clubs:                   # le contrôle bloque la publication
        vide = pd.DataFrame(columns=COLS_BUT[:11] + ["joueur", "_ligne_excel", "_onglet"])
        vide.attrs["source"] = "aucun"
        return vide, vide.copy()
    ref = pd.concat(clubs, ignore_index=True)
    ref.attrs["source"] = "clubs"
    return ref, ref.iloc[0:0]


PETITS_MOTS = {"de", "du", "des", "la", "le", "les", "et", "d", "l", "à", "aux", "sur"}


def casse_titre(texte: str) -> str:
    """Majuscules -> casse de titre, petits mots en minuscules sauf en tête (SALLE DU PALAIS DES SPORTS -> Salle du Palais des Sports)."""
    mots = re.split(r"(\s+|-|’|')", texte.lower())
    out = []
    for i, m in enumerate(mots):
        out.append(m if (m in PETITS_MOTS and i > 0) or not m.strip() else m[:1].upper() + m[1:])
    return "".join(out)


def lire_fiches(path=C.FICHIER_FICHES) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Retourne (clubs, joueurs, compos) depuis le fichier fiches (1 onglet par club)."""
    xl = pd.ExcelFile(path)
    clubs, joueurs, compos = [], [], []
    for s in xl.sheet_names:
        if s.lower().startswith("mode"):
            continue
        brut = pd.read_excel(xl, s, header=None)
        col0 = brut[0].astype("string").str.strip()
        # Bloc infos club : paires champ / valeur sous la ligne 'CLUB'
        info = {"club_court": s.strip()}
        debut = col0[col0 == "CLUB"].index[0]
        h_j = col0[col0 == "id_joueur"].index[0]
        for i in range(debut + 1, h_j):
            k = col0.iloc[i]
            if pd.notna(k) and k not in ("JOUEURS",):
                v = brut.iloc[i, 1]
                info[k.split(" (")[0]] = None if pd.isna(v) else str(v).strip()
        if isinstance(info.get("salle"), str) and info["salle"].isupper():     # « GYMNASE LAMBERDIERE » -> « Gymnase Lamberdière »
            info["salle"] = casse_titre(info["salle"])
        clubs.append(info)
        # Tableau joueurs : jusqu'à la première ligne totalement vide après l'en-tête
        fin = h_j + 1
        while fin < len(brut) and brut.iloc[fin].notna().any() and col0.iloc[fin] != "COMPO TYPE":
            fin += 1
        tj = brut.iloc[h_j + 1:fin].copy()
        tj.columns = [str(c).strip() for c in brut.iloc[h_j]]
        tj = tj[tj["nom_base"].notna()]
        tj["club_court"] = s.strip()
        tj["_ligne_excel"] = tj.index + 1
        joueurs.append(tj)
        # Compo type
        ct = col0[col0 == "COMPO TYPE"].index
        if len(ct):
            bloc = brut.iloc[ct[0] + 2: ct[0] + 7, :2]
            for _, r in bloc.iterrows():
                compos.append({"club_court": s.strip(), "poste_terrain": "Meneur" if str(r[0]).strip() == "Fixo" else r[0],
                               "id_joueur": None if pd.isna(r[1]) else str(r[1]).strip()})
    j = pd.concat(joueurs, ignore_index=True)
    j = j.drop(columns=[c for c in j.columns if "(info)" in str(c)])
    for c in ["id_joueur", "nom_base", "surnom", "prenom", "nom", "poste", "gardien", "pied",
              "nationalite", "photo", "credit_photo", "actif"]:
        if c in j:
            j[c] = nettoie(j[c])
    j["nom_base"] = j["nom_base"].str.upper()
    if "poste" in j:            # « Meneur » partout (ancien nom du poste : Fixo)
        j["poste"] = j["poste"].replace({"Fixo": "Meneur", "fixo": "Meneur"})
    if "nationalite" in j:      # orthographe des nationalités (joueurs de D1 masculine : « Français », pas « Française »)
        j["nationalite"] = j["nationalite"].replace(C.NATIONALITES)
    j["id_auto"] = j["id_joueur"].isna()
    j.loc[j["id_auto"], "id_joueur"] = j.loc[j["id_auto"], "nom_base"].map(slug)
    j["nom_affiche"] = [nom_affiche(s) if isinstance(s, str) and s.strip() else nom_affiche(b, p, n)
                        for s, b, p, n in zip(j["surnom"], j["nom_base"], j.get("prenom", [None] * len(j)), j.get("nom", [None] * len(j)))]
    return pd.DataFrame(clubs), j, pd.DataFrame(compos)


# ----------------------------------------------------------------- base
@dataclass
class Base:
    buts: pd.DataFrame             # 1 ligne = 1 but, avec passeur, ids et clubs courts
    matchs: pd.DataFrame           # 1 ligne = 1 match (score final, mi-temps)
    joueurs: pd.DataFrame          # référentiel joueurs (fiches + joueurs générés)
    clubs: pd.DataFrame            # référentiel clubs
    compos: pd.DataFrame
    anomalies: list = field(default_factory=list)
    penalites: list = field(default_factory=list)     # matchs perdus par pénalité (onglet PENALITES)

    # ---------- matchs perdus par pénalité
    # Le score officiel (od-oe, colonne pen = club sanctionné) s'affiche partout en façade (scores, résultats, classement).
    # Les buts du terrain restent dans base.buts pour les analyses (timeline, stats du match, stats des clubs).
    # Les classements et fiches joueurs utilisent base.buts_off : sans les buts des matchs perdus par pénalité.
    @property
    def buts_off(self) -> pd.DataFrame:
        cles = {(p["journee"], p["dom"]) for p in self.penalites}
        if not cles:
            return self.buts
        return self.buts[[(j, d) not in cles for j, d in zip(self.buts.journee, self.buts.club_dom)]]

    # ---------- état
    @property
    def bloquant(self) -> bool:
        return any(a.niveau == controles.BLOQUANT for a in self.anomalies)

    @property
    def journees(self) -> list[int]:
        return sorted(self.matchs.journee.unique().tolist())

    # ---------- classements
    def classement(self, lieu: str = "tous", jusqua: int | None = None) -> pd.DataFrame:
        """lieu : 'tous' | 'dom' | 'ext'. jusqua : dernière journée prise en compte."""
        m = self.matchs if jusqua is None else self.matchs[self.matchs.journee <= jusqua]
        lignes = []
        fin = jusqua if jusqua is not None else (int(m.journee.max()) if len(m) else 0)
        penal = {(p["journee"], p["dom"], p["ext"]): p["perdant"] for p in self.penalites if p["effet"] <= fin}
        for r in m.itertuples():
            perdant, bd, be = penal.get((r.journee, r.dom, r.ext)), r.bd, r.be
            if perdant:         # match perdu par pénalité : 0 but pour le fautif, 3 au minimum pour l'adversaire
                bd, be = (0, max(3, be)) if perdant == r.dom else (max(3, bd), 0)
            for club, bp, bc, cote in ((r.dom, bd, be, "dom"), (r.ext, be, bd, "ext")):
                if lieu != "tous" and lieu != cote:
                    continue
                res = "V" if bp > bc else ("N" if bp == bc else "D")
                lignes.append(dict(club=club, adv=r.ext if cote == "dom" else r.dom, journee=r.journee, BP=bp, BC=bc, res=res,
                                   malus=C.POINTS_PENALITE if club == perdant else 0))
        df = pd.DataFrame(lignes)
        out = []
        for club in self.clubs.club_court:
            d = df[df.club == club].sort_values("journee") if len(df) else df
            n = lambda x: int((d.res == x).sum()) if len(d) else 0
            out.append(dict(club=club, J=len(d), G=n("V"), N=n("N"), P=n("D"),
                            BP=int(d.BP.sum()) if len(d) else 0, BC=int(d.BC.sum()) if len(d) else 0,
                            malus=int(d.malus.sum()) if len(d) else 0,
                            forme="".join(d.res.tolist()[-5:]) if len(d) else ""))
        t = pd.DataFrame(out)
        t["Diff"] = t.BP - t.BC
        t["Pts"] = t.G * C.POINTS["V"] + t.N * C.POINTS["N"] + t.pop("malus")
        # Départage FFF (règlement général des championnats nationaux futsal, art. 6.3) :
        # points puis différence de buts des confrontations directes (classement général) entre clubs à égalité, puis différence générale, buts marqués.
        t["Pts_p"], t["Diff_p"] = 0, 0
        for pts, g in t.groupby("Pts"):
            if len(g) < 2 or not len(df) or lieu != "tous":       # tableaux domicile/extérieur : pas de confrontation directe complète
                continue
            ex = set(g.club)
            dd = df[df.club.isin(ex) & df.adv.isin(ex)]
            for club in ex:
                d = dd[dd.club == club]
                t.loc[t.club == club, "Pts_p"] = int((d.res == "V").sum()) * C.POINTS["V"] + int((d.res == "N").sum()) * C.POINTS["N"] + int(d.malus.sum())
                t.loc[t.club == club, "Diff_p"] = int(d.BP.sum() - d.BC.sum())
        t = t.sort_values(["Pts", "Pts_p", "Diff_p", "Diff", "BP", "club"], ascending=[False, False, False, False, False, True])
        t = t.drop(columns=["Pts_p", "Diff_p"])
        t.insert(0, "Rg", range(1, len(t) + 1))
        return t.reset_index(drop=True)

    # ---------- joueurs
    def stats_joueurs(self) -> pd.DataFrame:
        """Tableau complet façon FBref : 1 ligne par joueur ayant marqué ou passé."""
        bo = self.buts_off
        b = bo[bo.id_buteur.notna()]
        p = bo[bo.id_passeur.notna()]
        mj_club = self.classement().set_index("club").J
        rows = []
        ids = set(b.id_buteur) | set(p.id_passeur)
        jref = self.joueurs.set_index("id_joueur")
        tot_club = bo.groupby("club_marque").size()
        par_buteur = {k: g for k, g in b.groupby("id_buteur")}      # regroupés une seule fois (rapide)
        par_passeur = {k: g for k, g in p.groupby("id_passeur")}
        vide = b.iloc[0:0]
        for i in ids:
            bj = par_buteur.get(i, vide); pj = par_passeur.get(i, p.iloc[0:0])
            club = jref.club_court.get(i) if i in jref.index else (bj.club_marque.iloc[0] if len(bj) else pj.club_marque.iloc[0])
            grp = bj.groupe_origine.value_counts()
            nb = len(bj)
            rows.append({
                "id_joueur": i, "joueur": jref.nom_affiche.get(i, i), "club": club,
                "MJ_club": int(mj_club.get(club, 0)),
                "Buts": nb, "Passes": len(pj), "B+P": nb + len(pj),
                "Buts_1MT": int((bj.periode == 1).sum()), "Buts_2MT": int((bj.periode == 2).sum()),
                "Buts_dom": int((bj.club_marque == bj.club_dom).sum()),
                "Buts_ext": int((bj.club_marque == bj.club_ext).sum()),
                "Att_placee": int(grp.get("Attaque placée", 0)), "Transition": int(grp.get("Transition off", 0)),
                "Att_rapide": int(grp.get("Attaque rapide", 0)), "CPA": int(grp.get("CPA", 0)),
                "Power_play": int(grp.get("Power play", 0)), "Penalty": int(grp.get("Penalty", 0)),
                "Buts_ouverture": int(bj.ouverture.sum()),
                "Pct_buts_club": round(100 * nb / tot_club.get(club, 1)) if nb else 0,
            })
        df = pd.DataFrame(rows)
        df["Buts_par_match"] = (df.Buts / df.MJ_club.where(df.MJ_club > 0)).round(2)
        # contexte des buts (égalisateurs, vainqueurs, buts décisifs...) : 0 pour un joueur sans but
        ctx = contexte.stats_joueurs(b, self.matchs)
        df = df.merge(ctx, on="id_joueur", how="left")
        for c in list(contexte.COLS) + ["Dec_minute", "Triples"]:
            df[c] = df[c].fillna(0).astype(float if c == "Minute_moy" else int)
        return df.sort_values(["Buts", "B+P", "joueur"], ascending=[False, False, True]).reset_index(drop=True)

    def buteurs(self) -> pd.DataFrame:
        return self.stats_joueurs().query("Buts > 0")[["joueur", "club", "Buts", "Passes", "B+P"]]

    def passeurs(self) -> pd.DataFrame:
        s = self.stats_joueurs().query("Passes > 0")
        return s.sort_values(["Passes", "Buts", "joueur"], ascending=[False, False, True])[["joueur", "club", "Passes", "Buts", "B+P"]]

    def buts_plus_passes(self) -> pd.DataFrame:
        s = self.stats_joueurs()
        return s.sort_values(["B+P", "Buts", "joueur"], ascending=[False, False, True])[["joueur", "club", "B+P", "Buts", "Passes"]]

    # ---------- clubs
    def stats_club(self, club: str) -> dict:
        b = self.buts
        marques = b[b.club_marque == club]
        encaisses = b[b.club_encaisse == club]
        tr = lambda d: pd.cut(d.minute, bins=C.TRANCHES, labels=[f"{a+1}-{a+5}" for a in C.TRANCHES[:-1]]).value_counts().sort_index()
        return {
            "classement": self.classement().set_index("club").loc[club].to_dict(),
            "tranches_marques": tr(marques).to_dict(),
            "tranches_encaisses": tr(encaisses).to_dict(),
            "origines": marques.origine_but.value_counts().to_dict(),
            "origines_encaisses": encaisses.origine_but.value_counts().to_dict(),
            "buteurs": marques[marques.id_buteur.notna()].groupby("buteur").size().sort_values(ascending=False).to_dict(),
            "passeurs": marques[marques.id_passeur.notna()].groupby("passeur").size().sort_values(ascending=False).to_dict(),
            "matchs": self.matchs[(self.matchs.dom == club) | (self.matchs.ext == club)],
        }

    def stats_ligue(self) -> dict:
        b = self.buts
        return {
            "nb_buts": len(b), "nb_matchs": len(self.matchs),
            "buts_par_match": round(len(b) / max(len(self.matchs), 1), 2),
            "origines": b.origine_but.value_counts().to_dict(),
            "tranches": pd.cut(b.minute, bins=C.TRANCHES, labels=[f"{a+1}-{a+5}" for a in C.TRANCHES[:-1]]).value_counts().sort_index().to_dict(),
            "part_avec_passe": round(100 * b.id_passeur.notna().mean()),
        }

    def match(self, journee: int, dom: str) -> pd.DataFrame:
        """Timeline d'un match (dom = club court)."""
        return self.buts[(self.buts.journee == journee) & (self.buts.club_dom == dom)].sort_values(["minute", "score_dom_apres", "score_ext_apres"])


# ----------------------------------------------------------------- assemblage
def lire_penalites(path, vers_court: dict) -> list[dict]:
    """Onglet PENALITES du fichier buts (facultatif) : journee_match, equipe_domicile, equipe_exterieure, equipe_sanctionnee, compte_a_partir_de_J."""
    xl = pd.ExcelFile(path)
    if C.ONGLET_PENALITES not in xl.sheet_names:
        return []
    t = pd.read_excel(xl, C.ONGLET_PENALITES).dropna(subset=["journee_match"])
    out = []
    for r in t.itertuples():
        dom, ext, perdant = (vers_court.get(str(x).strip()) for x in (r.equipe_domicile, r.equipe_exterieure, r.equipe_sanctionnee))
        if dom and ext and perdant in (dom, ext):
            effet = r.journee_match if pd.isna(r.compte_a_partir_de_J) else r.compte_a_partir_de_J
            out.append(dict(journee=int(r.journee_match), dom=dom, ext=ext, perdant=perdant, effet=int(effet)))
    return out


def charger(f_buts=C.FICHIER_BUTS, f_passes=C.FICHIER_PASSES, f_fiches=C.FICHIER_FICHES) -> Base:
    anomalies = []
    bg, bc = lire_buts(f_buts)
    pg, pc = lire_passes(f_passes)
    clubs, joueurs, compos = lire_fiches(f_fiches)

    # 1. contrôles sur les sources brutes
    anomalies += controles.controle_buts(bg, bc)
    anomalies += controles.controle_passes(pg, pc, bg)
    anomalies += controles.controle_fiches(clubs, joueurs, compos)

    # 2. table des buts enrichie
    officiel_vers_court = dict(zip(clubs.nom_officiel, clubs.club_court))
    b = bg.copy()
    if "origine_but" not in b:
        b["origine_but"] = pd.NA
    for c in NUM:
        b[c] = pd.to_numeric(b[c], errors="coerce").astype("Int64")
    for src, dst in [("equipe_domicile", "club_dom"), ("equipe_exterieure", "club_ext"),
                     ("equipe_marque", "club_marque"), ("equipe_encaisse", "club_encaisse")]:
        b[dst] = b[src].map(officiel_vers_court)
    inconnus = set(b.equipe_marque) - set(officiel_vers_court)
    for o in sorted(inconnus):
        anomalies.append(controles.Anomalie(controles.BLOQUANT, "fiches",
                         f"Club '{o}' présent dans le fichier buts mais absent des fiches (nom_officiel)."))
    b["est_csc"] = b.joueur.str.upper() == C.CSC
    b["groupe_origine"] = b.origine_but.map(C.GROUPES_ORIGINE)
    b["ouverture"] = (b.score_dom_apres + b.score_ext_apres) == 1

    # passeur : jointure sur la clé unique du but
    p = pg.copy()
    for c in NUM:
        p[c] = pd.to_numeric(p[c], errors="coerce").astype("Int64")
    p = p[CLE_BUT + ["joueur"]].rename(columns={"joueur": "passeur_brut"})
    b = b.merge(p, on=CLE_BUT, how="left")
    b["passeur_brut"] = b.passeur_brut.where(b.passeur_brut.str.lower() != C.SANS_PASSE)

    # 3. rattachement aux id_joueur (nom_base + club), joueurs absents des fiches générés
    ref = {(r.nom_base, r.club_court): r.id_joueur for r in joueurs.itertuples()}
    ref_nom = joueurs.groupby("nom_base").id_joueur.first().to_dict()
    ids_noms = dict(zip(joueurs.id_joueur, joueurs.nom_base))
    surnoms = {}
    if "surnom" in joueurs:
        for r in joueurs[joueurs.surnom.notna()].itertuples():
            surnoms.setdefault(r.club_court, []).append((r.id_joueur, slug(r.surnom)))
    nouveaux = []

    def resoudre(nom, club):
        if pd.isna(nom):
            return None
        nom = nom.upper()
        if (nom, club) in ref:
            return ref[(nom, club)]
        if (nom, club) in C.ALIAS_JOUEURS and C.ALIAS_JOUEURS[(nom, club)] in ids_noms:   # orthographe confirmée par Victor
            ref[(nom, club)] = C.ALIAS_JOUEURS[(nom, club)]
            return ref[(nom, club)]
        if nom in ref_nom:     # présent dans les fiches mais sous un autre club
            anomalies.append(controles.Anomalie(controles.ALERTE, "fiches",
                             f"{nom} : fiche dans un autre club que {club} (transfert ?)."))
            return ref_nom[nom]
        i = slug(nom)
        # Accents, tirets et apostrophes ne comptent pas (RIAÑO = RIANO, EL-FENNI = EL FENNI) : même joueur, sans alerte
        connu = next((k for (n, c), k in ref.items() if c == club and slug(n) == i), None)
        # id déjà donné dans les fiches à un joueur du même club (ex. id felipe-feijao pour FELIPE DE SOUZA FRANCO)
        connu = connu or next((k for (n, c), k in ref.items() if c == club and k == i), None)
        # surnom de la fiche (ex. YANIS PUCH pour YANIS PUCH HERRANTZ, MARECO pour JULIO MARECO GALEANO)
        if not connu:
            mots = set(i.split("-"))
            cand = {k for k, sur in surnoms.get(club, []) if sur == i or set(sur.split("-")) <= mots}
            connu = cand.pop() if len(cand) == 1 else None
        # nom partiel : un nom contient l'autre, un seul joueur possible dans le club (JULES CASAMAYOU DIT BOUCAU)
        if not connu:
            mots = set(i.split("-"))
            cand = {k for (n, c), k in ref.items() if c == club and len(mots & set(slug(n).split("-"))) >= 2
                    and (set(slug(n).split("-")) <= mots or mots <= set(slug(n).split("-")))}
            if len(cand) == 1:
                connu = cand.pop()
                if (nom, club) not in C.RATTACHEMENTS_CONFIRMES:
                    anomalies.append(controles.Anomalie(controles.ALERTE, "orthographe",
                                     f"{nom} ({club}) rattaché à la fiche « {ids_noms.get(connu, connu)} » (nom partiel). "
                                     "Vérifier que c'est bien le même joueur."))
        if connu:
            ref[(nom, club)] = connu
            return connu
        pris = set(ref.values())
        if i in pris:          # même id qu'un joueur d'un autre club : on le rend unique
            i = next(f"{i}-{k}" for k in range(2, 99) if f"{i}-{k}" not in pris)
        nouveaux.append(dict(id_joueur=i, nom_base=nom, club_court=club, id_auto=True,
                             nom_affiche=nom_affiche(nom), absent_fiches=True))
        ref[(nom, club)] = i
        ref_nom[nom] = i
        return i

    b["id_buteur"] = [None if csc else resoudre(n, c) for n, c, csc in zip(b.joueur, b.club_marque, b.est_csc)]
    b["id_passeur"] = [resoudre(n, c) for n, c in zip(b.passeur_brut, b.club_marque)]
    if nouveaux:
        anomalies.append(controles.Anomalie(controles.ALERTE, "fiches",
                         f"{len(nouveaux)} joueur(s) absent(s) des fiches, id généré automatiquement : "
                         + ", ".join(n['nom_base'] for n in nouveaux)))
        joueurs = pd.concat([joueurs, pd.DataFrame(nouveaux)], ignore_index=True)
    noms = joueurs.set_index("id_joueur").nom_affiche
    b["buteur"] = b.id_buteur.map(noms).where(~b.est_csc, "CSC")
    b["passeur"] = b.id_passeur.map(noms)

    # 4. matchs (score final et mi-temps)
    rows = []
    for (j, d, e), m in b.groupby(["journee", "club_dom", "club_ext"]):
        m = m.sort_values(["score_dom_apres", "score_ext_apres"])
        mt = m[m.periode == 1]
        rows.append(dict(journee=int(j), dom=d, ext=e, bd=int(m.score_dom_apres.max()),
                         be=int(m.score_ext_apres.max()),
                         mt_d=int(mt.score_dom_apres.max()) if len(mt) else 0,
                         mt_e=int(mt.score_ext_apres.max()) if len(mt) else 0,
                         nb_buts=len(m)))
    matchs = pd.DataFrame(rows).sort_values(["journee", "dom"]).reset_index(drop=True)
    penalites = lire_penalites(f_buts, officiel_vers_court)
    pen = {(p["journee"], p["dom"]): p["perdant"] for p in penalites}
    matchs["pen"] = [pen.get((r.journee, r.dom), "") for r in matchs.itertuples()]
    matchs["od"] = [0 if r.pen == r.dom else (max(3, r.bd) if r.pen else r.bd) for r in matchs.itertuples()]
    matchs["oe"] = [0 if r.pen == r.ext else (max(3, r.be) if r.pen else r.be) for r in matchs.itertuples()]
    b = contexte.enrichir_buts(b, matchs)       # égalisateur, but vainqueur, score avant le but...
    anomalies += controles.controle_calendrier(matchs, len(clubs))
    anomalies += controles.controle_joueurs(b)

    return Base(buts=b, matchs=matchs, joueurs=joueurs, clubs=clubs, compos=compos, anomalies=anomalies,
                penalites=penalites)
