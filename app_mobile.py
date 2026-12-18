"""
D1 Futsal · appli mobile.
Lancer en local : streamlit run app_mobile.py
Adresses partageables : /matchs?j=3 · /match?j=3&dom=GARGES · /classements?vue=passeurs
                        /club?id=LAVAL · /joueur?id=bilal-bakkali · /methodo
La navigation se fait sans rechargement (voir nav.py).
"""
from __future__ import annotations
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import sys
import threading

import pandas as pd
import streamlit as st


def _modules_du_site():
    """{nom: (module, date du fichier)} pour les fichiers .py du site déjà chargés."""
    ici = os.path.dirname(os.path.abspath(__file__))
    out = {}
    for nom, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None) or ""
        if nom != "__main__" and f.endswith(".py") and os.path.dirname(os.path.abspath(f)) == ici:
            out[nom] = (mod, os.path.getmtime(f) if os.path.exists(f) else 0)
    return out


def _recharger_modules():
    """Après un Push, Streamlit Cloud relance app_mobile.py mais garde en mémoire les anciens data.py,
    components.py... (d'où des erreurs « AttributeError » qui obligeaient à faire Reboot app).
    Chaque module du site porte la date de son fichier au moment où il a été lu : si un fichier a changé
    depuis, on oublie tous les modules du site et ils sont relus juste après, par les import ci-dessous."""
    mods = _modules_du_site()
    if any(getattr(m, "_d1_date", t) != t for m, t in mods.values()):
        for nom in mods:
            sys.modules.pop(nom, None)


def _dater_modules():
    for m, t in _modules_du_site().values():
        if not hasattr(m, "_d1_date"):
            m._d1_date = t


# Un seul visiteur à la fois recharge et importe les modules du site : sans ce verrou, un visiteur qui arrivait
# pendant le rechargement d'un autre (juste après un Push) tombait sur une erreur KeyError à l'import.
# Le verrou est rangé dans sys, qui n'est jamais rechargé.
_VERROU = sys.__dict__.setdefault("_d1_verrou_imports", threading.RLock())
with _VERROU:
    _recharger_modules()

    import config as C
    import data
    import re

    import nav
    import edf
    import edf_pages
    import analyse
    import blocs
    import contexte
    import rapports
    import visites
    import recherche
    import site_ordi
    from nav import Sortie
    from textes import charger_textes
    import components as ui
    from components import e, fr
    from theme import CSS, PAPER, INK, RED, MUTED, LINE, SERIF, COND
    _dater_modules()

st.set_page_config(page_title="D1 Futsal", page_icon="⚽", layout="centered", initial_sidebar_state="collapsed")
nav.reset()


def est_ordi() -> bool:
    """Ordinateur ou téléphone : choix manuel s'il existe, sinon d'après le navigateur."""
    if "mode" in st.session_state:
        return st.session_state.mode == "ordi"
    ua = (st.context.headers.get("User-Agent") or "") if hasattr(st, "context") else ""
    return not re.search(r"Mobi|Android|iPhone|iPad|iPod", ua)


ORDI = est_ordi()
st.html(CSS + nav.CSS_NAV + ui.CSS_LIENS + (site_ordi.CSS_ORDI if ORDI else ""))
st.html(ui.SCRIPT_LIENS, unsafe_allow_javascript=True)

ORIG = {"attaque placée": "Attaque placée", "attaque rapide": "Attaque rapide", "transition off": "Transition off",
        "corner": "Corner", "touche off": "Touche off", "touche def": "Touche déf.", "coup franc": "Coup franc",
        "jet franc": "Jet franc", "power play": "Power play", "penalty": "Penalty", "csc": "CSC"}


def lib_origine(v) -> str:
    """Libellé d'une origine de but. Une origine pas encore saisie s'affiche proprement."""
    return "Origine à préciser" if pd.isna(v) else ORIG.get(v, str(v))


# ------------------------------------------------------------------ données (cache invalidé si un fichier change)
def _empreinte():
    fichiers = [C.FICHIER_BUTS, C.FICHIER_PASSES, C.FICHIER_FICHES, C.FICHIER_TEXTES]
    # le code qui lit les fichiers compte aussi : une nouvelle version recalcule tout
    ici = os.path.dirname(os.path.abspath(__file__))
    fichiers += [os.path.join(ici, f) for f in ("data.py", "contexte.py", "controles.py", "analyse.py", "rapport_stats.py", "rapports.py", "edf.py")]
    return tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in fichiers)


@st.cache_resource(show_spinner=False)
def _base(cle):          # paramètre sans "_" : Streamlit en tient compte, le cache se renouvelle quand un fichier change
    b = data.charger()
    # textes publiés : les noms de famille des joueurs passent en majuscules, même dans les textes déjà validés
    clubs = set(b.clubs.club_court) | set(b.clubs.nom_affiche.dropna()) | set(C.NOMS_CLUBS.values())
    return b, {k: data.noms_en_majuscules(v, b.joueurs, clubs) for k, v in charger_textes().items()}


base, TEXTES = _base(_empreinte())
qp = st.query_params

NOMS = {r.club_court: (r.nom_affiche if isinstance(getattr(r, "nom_affiche", None), str) and r.nom_affiche
                       else C.NOMS_CLUBS.get(r.club_court, r.club_court)) for r in base.clubs.itertuples()}


@st.cache_resource(show_spinner=False)
def _derives(cle):
    """Classement et stats joueurs : calculés une fois par version des fichiers, pas à chaque clic."""
    return base.classement(), base.stats_joueurs()


CLASSEMENT, STATS = _derives(_empreinte())
DERNIERE = max(base.journees) if base.journees else 1


@st.cache_resource(show_spinner=False)
def _contexte(cle):
    """Déroulé des matchs, rangs par journée, records et séries (nouvelles stats du 12/11)."""
    dr = contexte.deroules(base.buts, base.matchs)
    return {"dr": dr, "rangs": contexte.rangs(base), "records": contexte.records(base.buts, base.matchs, dr, NOMS),
            "series": contexte.series(dr, NOMS)}


CTX = _contexte(_empreinte())
RAPPORTS, ANOM_RAPPORTS = rapports.lister(base)


@st.cache_resource(show_spinner=False)
def _analyses(cle):      # idem : un nouveau rapport PDF est lu sans redémarrer le site
    return analyse.preparer(base, RAPPORTS)


# chiffres lus dans les rapports PDF (recalculés seulement si un fichier change)
_res = _analyses((_empreinte(), tuple((p, os.path.getmtime(p)) for p in sorted(RAPPORTS.values()))))
if len(_res) != 3:      # résultat gardé en mémoire par une ancienne version du code : on recalcule
    _analyses.clear()
    _res = _analyses((_empreinte(), tuple((p, os.path.getmtime(p)) for p in sorted(RAPPORTS.values()))))
ANALYSES, _anom, _sans_fiche = _res


@st.cache_resource(show_spinner=False)
def _edf(cle):
    """Onglet Équipe de France : calendrier, rapports et données du générateur (relus si un fichier change)."""
    return edf.charger(base)


EDF = _edf((_empreinte(), edf.empreinte()))
ANOM_RAPPORTS = ANOM_RAPPORTS + _anom
# tous les joueurs du site : fiches + buteurs/passeurs + joueurs vus seulement dans un rapport de match
JOUEURS = pd.concat([base.joueurs, pd.DataFrame(_sans_fiche)], ignore_index=True) if _sans_fiche else base.joueurs
JREF = JOUEURS.drop_duplicates("id_joueur").set_index("id_joueur")
ui.declarer_images(base.clubs, JOUEURS)      # noms de fichiers des logos et photos saisis dans le fichier fiches
ui.CLUBS_LIENS.clear(); ui.CLUBS_LIENS.update(NOMS)          # logos et noms de clubs cliquables vers leur fiche
ui.JOUEURS_LIENS.clear(); ui.JOUEURS_LIENS.update(JREF.index.dropna())


@st.cache_data(show_spinner=False)
def _pages_rapport(chemin, mtime, largeur):
    return rapports.pages_png(chemin, largeur)


def bouton_pdf(chemin):
    with open(chemin, "rb") as f:
        st.download_button("Télécharger le rapport complet (PDF)", f.read(), file_name=os.path.basename(chemin), mime="application/pdf", type="primary")


def afficher_rapport(chemin, colonnes=1, largeur=900):
    """Secours si les chiffres du rapport n'ont pas pu être lus : les pages du PDF."""
    bouton_pdf(chemin)
    pages = _pages_rapport(chemin, os.path.getmtime(chemin), largeur)
    for k in range(0, len(pages), colonnes):
        cols = st.columns(colonnes) if colonnes > 1 else [st.container()]
        for c, img in zip(cols, pages[k:k + colonnes]):
            with c:
                st.image(img, use_container_width=True)


def bascule():
    """Lien pour forcer l'autre version (mobile / ordinateur)."""
    lib = "Passer à la version mobile" if ORDI else "Passer à la version ordinateur"
    with st.container(key="bascule"):
        if st.button(lib, type="tertiary"):
            st.session_state.mode = "mobile" if ORDI else "ordi"
            st.rerun()


def param_int(nom, defaut):
    try:
        return int(qp.get(nom, defaut))
    except (TypeError, ValueError):
        return defaut


def param_choix(nom, choix, defaut):
    v = qp.get(nom, defaut)
    return v if v in choix else defaut


# ------------------------------------------------------------------ cadre commun
def topnav(active):
    items = [("une", "La Une", "une"), ("match", "Matchs", "matchs"), ("class", "Classement", "classements"),
             ("club", "Clubs", "clubs"), ("joueur", "Joueurs", "joueurs"), ("edf", "France", "edf")]
    o = Sortie()
    o.rangee([(ui.nav_item(k, lab, k == active), cible, {}) for k, lab, cible in items], key="topnav")


def entete(o: Sortie, titre, sous=None, retour=None):
    """Titre de page, avec flèche retour cliquable si `retour` = (page, params)."""
    avant = nav.voisin(-1) or retour          # page précédente, sinon la page parente
    apres = nav.voisin(+1)
    items = [(f'<div style="margin-right: 10px">{ui.fleche(-1, bool(avant), 36)}</div>', avant[0] if avant else None, avant[1] if avant else None, "content"),
             (ui.titre_bar(titre, sous), None, None, "stretch"),
             (ui.fleche(+1, bool(apres), 36), apres[0] if apres else None, apres[1] if apres else None, "content")]
    o.rangee(items, style="bar")


def onglets(o: Sortie, page, base_params, liste, actif):
    o.rangee([(ui.tab_item(lab, k == actif), page, {**base_params, "onglet": k}, "content") for k, lab in liste], style="tabs")


def pieds(o: Sortie):
    o.add(ui.footer())
    o.lien(f'<div style="padding: 0 16px 8px; font-size: 11px; color: {MUTED}; text-decoration: underline">Méthodologie et sources</div>', "methodo")
    o.fin()
    bascule()


# ================================================================== LA UNE
def page_une():
    """La Une : l'essentiel de la journée d'abord (match, France, résultats, classement), puis les leaders et les records."""
    topnav("une")
    o = Sortie()
    j = param_int("j", DERNIERE)
    m = base.matchs[base.matchs.journee == j]
    m = m.assign(bd=m.od, be=m.oe)        # La Une : score officiel (match perdu par pénalité)
    b = base.buts[base.buts.journee == j]
    entete(o, "D1 Futsal", f"Saison {C.SAISON}")
    o.rangee([(ui.pill_item(f"J{x}", x == j), "une", {"j": x}, "content") for x in base.journees], style="pills")
    if m.empty:
        o.add(ui.section(ui.empty("Pas encore de match pour cette journée."))); o.fin(); return
    top = m.sort_values(["nb_buts", "dom"], ascending=[False, True]).iloc[0]
    titre, chapo = TEXTES.get(f"une:J{j}"), TEXTES.get(f"match:J{j}:{top.dom}")
    ecart = m.assign(d=(m.bd - m.be).abs()).sort_values("d", ascending=False).iloc[0]
    # 1. le match de la journée, avec les chiffres de la journée en pied de carte
    chiffre = lambda v, l: (f'<div style="flex: 1; text-align: center"><div style="font-family: {SERIF}; font-size: 22px; line-height: 1">{v}</div>'
                            f'<div style="font-family: {COND}; font-size: 10px; letter-spacing: 0.08em; color: #D9D2C6; margin-top: 3px">{l}</div></div>')
    card = (f'<div style="margin: 4px 16px 0; background: {INK}; color: #fff; border-radius: 12px; overflow: hidden"><div style="padding: 16px 16px 14px">'
            f'<div style="font-family: {COND}; font-weight: 700; font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase; color: #F2B8C0">Le match de la journée {j}</div>'
            f'<div style="display: flex; align-items: center; justify-content: space-between; margin-top: 12px">'
            f'<div style="display: flex; flex-direction: column; align-items: center; gap: 6px; width: 96px">{ui.logo_or_badge(top.dom, 44, 12, False)}<span style="font-weight: 600; font-size: 13px">{ui.lien_club(top.dom, e(NOMS[top.dom]))}</span></div>'
            f'<div style="text-align: center"><div style="font-family: {SERIF}; font-size: 54px; line-height: 1">{top.bd}-{top.be}</div>'
            f'<div style="font-family: {COND}; font-size: 11px; letter-spacing: 0.08em; color: #D9D2C6; margin-top: 4px">{"PÉNALITÉ" if top.pen else f"MI-TEMPS {top.mt_d}-{top.mt_e}"}</div></div>'
            f'<div style="display: flex; flex-direction: column; align-items: center; gap: 6px; width: 96px">{ui.logo_or_badge(top.ext, 44, 12, False)}<span style="font-weight: 600; font-size: 13px">{ui.lien_club(top.ext, e(NOMS[top.ext]))}</span></div></div>'
            + (f'<div style="font-family: {SERIF}; font-size: 21px; line-height: 1.15; margin-top: 14px">{e(titre)}</div>' if titre else "")
            + (f'<div style="font-size: 13px; color: #D9D2C6; margin-top: 6px">{e(chapo)}</div>' if chapo else "")
            + f'</div><div style="display: flex; border-top: 1px solid #333; padding: 10px 6px">{chiffre(len(b), f"BUTS EN J{j}")}{chiffre(fr(len(b) / len(m)), "BUTS / MATCH")}'
            f'{chiffre(f"{max(ecart.bd, ecart.be)}-{min(ecart.bd, ecart.be)}", "PLUS LARGE ÉCART")}</div></div>')
    o.lien(card, "match", j=j, dom=top.dom)
    # 2. l'Équipe de France, en bandeau court : visible sans repousser la D1
    fr_html, fr_id = edf.encart_une(EDF, mobile=True, court=True)
    if fr_html:
        o.lien(f'<div style="margin: 12px 16px 0">{fr_html}</div>', "edfmatch", id=fr_id)
    # 3. résultats de la journée
    o.add(ui.section(ui.kicker(f"Résultats · J{j}"), pad="24px 16px 10px") + f'<div style="border-top: 1px solid {LINE}"></div>')
    for r in m.sort_values("nb_buts", ascending=False).itertuples():
        o.lien(ui.match_row(r, NOMS, (r.journee, r.dom) in RAPPORTS), "match", j=r.journee, dom=r.dom)
    # 4. classement (top 5)
    o.add(ui.section(ui.kicker(f"Classement · après J{DERNIERE}"), pad="24px 16px 6px"))
    for r in CLASSEMENT.head(5).itertuples():
        o.lien(f'<div style="display: flex; align-items: center; gap: 10px; padding: 10px 16px; border-bottom: 1px solid {LINE}; {"box-shadow: inset 4px 0 0 " + RED if r.Rg <= C.NB_PLAYOFFS else ""}">'
               f'<span style="width: 18px; font-family: {COND}; font-weight: 700">{r.Rg}</span>{ui.logo_or_badge(r.club, 24, 8)}'
               f'<span style="flex: 1; font-weight: 600">{e(NOMS[r.club])}</span><span style="font-family: {COND}; color: {MUTED}; width: 34px; text-align: right">{r.Diff:+d}</span>'
               f'<span style="font-family: {SERIF}; font-size: 18px; width: 28px; text-align: right">{r.Pts}</span></div>', "club", id=r.club)
    o.lien(lien_rouge("CLASSEMENT COMPLET"), "classements")
    # 5. leaders : podium des buteurs, puis passeurs et décisifs en listes courtes
    o.add(ui.section(ui.kicker("Meilleurs buteurs") + '<div style="height: 12px"></div>', pad="24px 16px 0"))
    cartes = []
    for i, r in enumerate(STATS[STATS.Buts > 0].head(3).itertuples()):
        dark = i == 0
        nom = r.joueur.split()
        cartes.append((f'<div style="height: 100%; box-sizing: border-box; background: {INK if dark else PAPER}; color: {"#fff" if dark else INK}; border: 1.5px solid {INK}; '
                       f'border-radius: 10px; padding: 12px 10px; display: flex; flex-direction: column; gap: 6px">'
                       f'<div style="font-family: {SERIF}; font-size: 34px; line-height: 1">{r.Buts}</div>'
                       f'<div style="font-weight: 700; font-size: 13px; line-height: 1.15">{e(nom[0])}<br>{e(" ".join(nom[1:3]))}</div>'
                       f'<div style="font-family: {COND}; font-weight: 600; font-size: 11px; letter-spacing: 0.06em; text-transform: uppercase; color: {"#E9E2D5" if dark else MUTED}">{ui.lien_club(r.club, e(NOMS.get(r.club, r.club)))}</div></div>',
                       "joueur", {"id": r.id_joueur}))
    o.flush()          # le titre s'affiche avant le conteneur du podium (sinon décalé de 16 px)
    with st.container(key="pad-buteurs"):
        o.rangee(cartes, style="cards")
    o.lien(lien_rouge("TOUS LES BUTEURS"), "classements", vue="buteurs")
    for titre_l, col, d, vue, sous in [
            ("Meilleurs passeurs", "Passes", STATS[STATS.Passes > 0].sort_values(["Passes", "Buts", "joueur"], ascending=[False, False, True]), "passeurs",
             lambda r: f"{r.Buts} b · {r.Passes} p"),
            ("Buts décisifs", "Decisifs", contexte.classer_decisifs(STATS), "decisifs",
             lambda r: f"{int(r.Dec_V)} victoire{'s' if r.Dec_V > 1 else ''} · {int(r.Dec_N)} nul{'s' if r.Dec_N > 1 else ''} · {int(r.Pts_rapportes)} pt{'s' if r.Pts_rapportes > 1 else ''}"
             + (f" · {int(r.PD_dec)} passe{'s' if r.PD_dec > 1 else ''} déc." if r.PD_dec else ""))]:
        o.add(ui.section(ui.kicker(titre_l), pad="24px 16px 4px"))
        for k, (_, r) in enumerate(d.head(3).iterrows(), 1):
            rg = int(r.rang) if "rang" in r else k
            o.lien(ui.rank_row(rg, r.joueur, "", int(r[col]), rg == 1, sous_html=f"{ui.lien_club(r.club, e(NOMS.get(r.club, r.club)))} · {sous(r)}"), "joueur", id=r.id_joueur)
        o.lien(lien_rouge("TOUT LE CLASSEMENT"), "classements", vue=vue)
    # 6. records et séries, condensés
    section_records(o, j)
    pieds(o)


def lien_rouge(txt):
    return (f'<div style="display: flex; justify-content: flex-end; align-items: center; min-height: 40px; padding: 0 16px; font-family: {COND}; font-weight: 700; '
            f'font-size: 12px; letter-spacing: 0.08em; color: {RED}">{txt}</div>')


def section_records(o: Sortie, j):
    """Records et séries de la D1 : séries en un bloc, 4 records, le reste sur demande."""
    if not (CTX["series"] or CTX["records"]):
        return
    plus = qp.get("rec") == "1"
    recs = CTX["records"] if plus else CTX["records"][:4]
    o.add(ui.section(ui.kicker("Records et séries · depuis la J1"), pad="24px 16px 10px") + blocs.series_ligne(CTX["series"], "0 16px 6px"))
    for r in recs:
        if r.get("lien"):
            o.lien(blocs.record_ligne(r, compact=True), "match", j=r["lien"][0], dom=r["lien"][1])
        elif r.get("joueur"):
            o.lien(blocs.record_ligne(r, compact=True), "joueur", id=r["joueur"])
        else:
            o.add(blocs.record_ligne(r, compact=True))
    if len(CTX["records"]) > 4:
        lib = "MOINS DE RECORDS" if plus else f"TOUS LES RECORDS ({len(CTX['records'])})"
        o.lien(lien_rouge(lib), "une", **({"j": j} if plus else {"j": j, "rec": 1}))


# ================================================================== MATCHS
def page_matchs():
    topnav("match")
    o = Sortie()
    j = param_int("j", DERNIERE)
    entete(o, "Matchs", f"Journée {j}")
    o.rangee([(ui.pill_item(f"J{x}", x == j), "matchs", {"j": x}, "content") for x in base.journees], style="pills")
    o.add(f'<div style="border-top: 1px solid {LINE}"></div>')
    for r in base.matchs[base.matchs.journee == j].itertuples():
        o.lien(ui.match_row(r, NOMS, (r.journee, r.dom) in RAPPORTS), "match", j=r.journee, dom=r.dom)
    pieds(o)


def page_match():
    topnav("match")
    o = Sortie()
    j, dom = param_int("j", DERNIERE), qp.get("dom")
    mm = base.matchs[(base.matchs.journee == j) & (base.matchs.dom == dom)]
    if mm.empty:
        entete(o, "Match", retour=("matchs", {})); o.add(ui.section(ui.empty("Match introuvable."))); o.fin(); return
    m = mm.iloc[0]
    b = base.match(j, dom)
    rapport = RAPPORTS.get((j, dom))
    onglet = param_choix("onglet", ["resume", "timeline", "stats"] + (["rapport"] if rapport else []), "resume")

    def buteurs(club, align):
        d = b[b.club_marque == club]
        court = lambda n: n if n == "CSC" or len(n.split()) == 1 else " ".join(n.split()[1:])
        parts = [f'{ui.lien_joueur(g.id_buteur.iloc[0], e(court(n)))} ' + " ".join(f"{x}\u2019" for x in g.minute) for n, g in d.groupby("buteur", sort=False)]
        return f'<div style="text-align: {align}">{" · ".join(parts)}</div>'
    entete(o, f"{NOMS[m.dom]} - {NOMS[m.ext]}", f"Journée {j} · Terminé", retour=("matchs", {"j": j}))
    cm = dict(zip((m.dom, m.ext), ui.couleurs_match(m.dom, m.ext)))
    equipe = lambda club, dark: (f'<div style="display: flex; flex-direction: column; align-items: center; gap: 6px; padding-top: 18px">'
                                 f'{ui.logo_or_badge(club, 52, 13, dark)}<span style="font-weight: 600; text-align: center">{ui.lien_club(club, e(NOMS[club]))}</span>'
                                 f'<div style="width: 56px">{ui.bande_club(cols=cm[club], h=5)}</div></div>')
    od, oe = ui.score_officiel(m)
    sous = (f'<div style="font-family: {COND}; font-weight: 700; font-size: 12px; color: {RED}; letter-spacing: 0.08em; margin-top: 4px">PÉNALITÉ</div>'
            f'<div style="font-family: {COND}; font-weight: 600; font-size: 11px; color: {MUTED}; letter-spacing: 0.06em; margin-top: 2px">SUR LE TERRAIN {m.bd}-{m.be}</div>') if m.pen else \
           f'<div style="font-family: {COND}; font-weight: 600; font-size: 12px; color: {MUTED}; letter-spacing: 0.08em; margin-top: 4px">MI-TEMPS {m.mt_d}-{m.mt_e}</div>'
    score = (f'<div style="text-align: center; padding-top: 18px"><div style="font-family: {SERIF}; font-size: 60px; line-height: 1">{od}<span style="color: {MUTED}">-</span>{oe}</div>'
             + sous + '</div>')
    with st.container(key="scorebox"):
        o.rangee([(equipe(m.dom, True), "club", {"id": m.dom}, 100), (score, None, None, "stretch"), (equipe(m.ext, False), "club", {"id": m.ext}, 100)], style="cards")
        if m.pen:
            o.add(f'<div style="padding: 10px 16px 0; font-size: 12px; color: {MUTED}; text-align: center">Match perdu par pénalité par {e(NOMS[m.pen])} (décision FFF). '
                  f'Buteurs et stats ci-dessous : ceux du terrain ({m.bd}-{m.be}), non comptés dans les classements des joueurs.</div>')
        o.add(f'<div style="display: grid; grid-template-columns: minmax(0,1fr) minmax(0,1fr); gap: 12px; padding: 12px 16px 14px; font-size: 12px; color: {MUTED}">'
              f'{buteurs(m.dom, "right")}{buteurs(m.ext, "left")}</div>')
        o.flush()
    onglets(o, "match", {"j": j, "dom": dom}, [("resume", "Résumé"), ("timeline", "Timeline"), ("stats", "Stats")]
            + ([("rapport", "Analyse")] if rapport else []), onglet)
    if onglet == "resume":
        txt = TEXTES.get(f"match:J{j}:{dom}")
        n_d = b[(b.club_marque == m.dom) & b.id_buteur.notna()].id_buteur.nunique()
        n_e = b[(b.club_marque == m.ext) & b.id_buteur.notna()].id_buteur.nunique()
        ess = f'<div style="font-family: {SERIF}; font-size: 21px; line-height: 1.2; margin-top: 10px">{e(txt)}</div>' if txt else ""
        o.add(ui.section(ui.kicker("L\u2019essentiel") + ess + ui.tiles(ui.tile(len(b), "buts", "dark"), ui.tile(f"{n_d}-{n_e}", "buteurs différents"),
                                                                       ui.tile(int(b.id_passeur.notna().sum()), "buts avec passe", "red")), pad="16px 16px 0"))
        o.add(ui.section(ui.kicker("Le fil du match") + f'<div style="margin-top: 10px">{blocs.fil_du_match(b, m.dom, m.ext, NOMS, ORIG, 358, 230, cols=ui.couleurs_match(m.dom, m.ext))}</div>'))
        o_d, o_e = b[b.club_marque == m.dom].origine_but.value_counts(), b[b.club_marque == m.ext].origine_but.value_counts()
        keys = sorted(set(o_d.index) | set(o_e.index), key=lambda k: -(o_d.get(k, 0) + o_e.get(k, 0)))
        o.add(ui.section(ui.kicker("D\u2019où viennent les buts") + '<div style="margin-top: 10px">'
                         + ui.mirror([(ORIG.get(k, k), int(o_d.get(k, 0)), int(o_e.get(k, 0))) for k in keys], NOMS[m.dom], NOMS[m.ext], cols=ui.couleurs_match(m.dom, m.ext)) + "</div>"))
    elif onglet == "timeline":
        o.add(ui.section(ui.kicker(f"Les {len(b)} buts"), pad="16px 16px 6px"))
        mt = False
        for r in b.itertuples():
            if r.periode == 2 and not mt:
                o.add(f'<div style="display: flex; align-items: center; gap: 10px; margin: 6px 16px"><div style="flex: 1; height: 1px; background: {INK}"></div>'
                      f'<div style="font-family: {COND}; font-weight: 700; font-size: 11px; letter-spacing: 0.12em">MI-TEMPS · {m.mt_d}-{m.mt_e}</div><div style="flex: 1; height: 1px; background: {INK}"></div></div>')
                mt = True
            home = r.club_marque == m.dom
            passe = f'<span style="font-size: 12px">passe {ui.lien_joueur(r.id_passeur, e(r.passeur))}</span>' if isinstance(r.passeur, str) else ""
            card = (f'<div style="display: flex; flex-direction: column; gap: 2px; {"align-items: flex-end; text-align: right" if home else ""}">'
                    f'<span style="font-weight: 700; font-size: 14px">{ui.lien_joueur(r.id_buteur, e(r.buteur))}</span>{passe}'
                    f'<span style="font-family: {COND}; font-weight: 600; font-size: 11px; letter-spacing: 0.06em; text-transform: uppercase; color: {MUTED}">{e(lib_origine(r.origine_but))}</span></div>')
            mid = (f'<div style="display: flex; flex-direction: column; align-items: center"><span style="font-family: {COND}; font-weight: 700; font-size: 12px; color: {RED}">{r.minute}\u2019</span>'
                   f'<span style="font-family: {SERIF}; font-size: 17px; line-height: 1.1">{r.score_dom_apres}-{r.score_ext_apres}</span></div>')
            ligne = (f'<div style="display: grid; grid-template-columns: minmax(0,1fr) 58px minmax(0,1fr); align-items: center; gap: 6px; padding: 8px 16px; border-bottom: 1px dashed {LINE}">'
                     f'{card if home else "<div></div>"}{mid}{"<div></div>" if home else card}</div>')
            if isinstance(r.id_buteur, str) and r.id_buteur:
                o.lien(ligne, "joueur", id=r.id_buteur)
            else:
                o.add(ligne)
    elif onglet == "stats":
        rows = []
        for lab, f in [("Buts 1re mi-temps", lambda d: (d.periode == 1).sum()), ("Buts 2e mi-temps", lambda d: (d.periode == 2).sum()),
                       ("Buts avec passe", lambda d: d.id_passeur.notna().sum()), ("Buteurs différents", lambda d: d.id_buteur.nunique()),
                       ("Buts 5 dernières min.", lambda d: (d.minute > 35).sum())]:
            rows.append((lab, int(f(b[b.club_marque == m.dom])), int(f(b[b.club_marque == m.ext]))))
        o.add(ui.section(ui.kicker("Face-à-face") + '<div style="margin-top: 10px">' + ui.mirror(rows, NOMS[m.dom], NOMS[m.ext], mid_w=130, cols=ui.couleurs_match(m.dom, m.ext)) + "</div>", pad="16px 16px 0"))
        o.add(ui.section(ui.empty("Stats détaillées (tirs, duels, pertes, gardiens) : voir l’onglet Analyse." if rapport
                                  else "Stats détaillées (tirs, duels, pertes, gardiens) disponibles quand le match est analysé.")))
    else:
        r = ANALYSES.get((j, dom))
        if r is None:       # chiffres non lus : on montre les pages du PDF
            o.add(ui.section(ui.kicker("Rapport d’analyse"), pad="16px 16px 10px"))
            o.fin()
            with st.container(key="rapport-m"):
                afficher_rapport(rapport, colonnes=1, largeur=700)
        else:
            c = r["collectif"]
            o.add(ui.section(ui.kicker("L’analyse en chiffres") + ui.tiles(
                ui.tile(f"{analyse.conversion(r, 0)} %", f"tirs cadrés convertis {e(NOMS[m.dom])}", "dark", 30),
                ui.tile(f"{analyse.conversion(r, 1)} %", f"tirs cadrés convertis {e(NOMS[m.ext])}", "red", 30),
                ui.tile(f"{c['tirs'][0]}-{c['tirs'][1]}", "tirs", numsize=30)), pad="16px 16px 0"))
            o.add(ui.section(ui.kicker("Face-à-face") + '<div style="height: 10px"></div>' + analyse.miroir(analyse.face_a_face(r), NOMS[m.dom], NOMS[m.ext], mid_w=112)))
            o.add(ui.section(ui.kicker("Les tirs") + '<div style="height: 12px"></div>' + analyse.bloc_tirs(r, NOMS)))
            o.add(ui.section(ui.kicker("Gardiens") + '<div style="display: flex; flex-direction: column; gap: 8px; margin-top: 12px">'
                             + "".join(analyse.cartes_gardiens(r, NOMS)) + "</div>"))
            k = 1 if qp.get("eq") == "1" else 0
            o.add(ui.section(ui.kicker("Joueurs de champ"), pad="22px 16px 0"))
            o.rangee([(ui.pill_item(NOMS[r["clubs"][x]], x == k), "match", {"j": j, "dom": dom, "onglet": "rapport", "eq": x}, "content") for x in (0, 1)], style="pills")
            head, lignes = analyse.tableau_joueurs(r, k, analyse.COLS_MOBILE, pad="16px")
            o.add(head)
            for h, i in lignes:
                if i:
                    o.lien(h, "joueur", id=i)
                else:
                    o.add(h)
            o.add(f'<div style="padding: 12px 16px 14px; font-size: 11px; color: {MUTED}; line-height: 1.5">{analyse.LEGENDE}</div>')
            o.fin()
            with st.container(key="rapport-m"):
                bouton_pdf(rapport)
    pieds(o)


# ================================================================== CLASSEMENTS
def page_classements():
    topnav("class")
    o = Sortie()
    vue = param_choix("vue", ["equipes", "buteurs", "passeurs", "bp", "decisifs"], "equipes")
    lieu = param_choix("lieu", ["tous", "dom", "ext"], "tous")
    entete(o, "Classements", f"D1 · Après J{DERNIERE}")
    o.rangee([(ui.seg_item(lab, k == vue), "classements", {"vue": k}) for k, lab in
              [("equipes", "Équipes"), ("buteurs", "Buteurs"), ("passeurs", "Passeurs"), ("bp", "B+P"), ("decisifs", "Décisifs")]], style="seg")
    if vue == "equipes":
        o.rangee([(ui.pill_item(lab, k == lieu), "classements", {"vue": "equipes", "lieu": k}, "content") for k, lab in
                  [("tous", "Général"), ("dom", "Domicile"), ("ext", "Extérieur")]], style="pills")
        grid = "grid-template-columns: 20px 26px minmax(0,1fr) 36px 18px 18px 18px 18px 30px"
        o.add(f'<div style="display: grid; {grid}; gap: 6px; padding: 6px 12px; font-family: {COND}; font-weight: 700; font-size: 11px; color: {MUTED}; border-bottom: 2px solid {INK}">'
              f'<span>#</span><span></span><span>ÉQUIPE</span><span style="text-align:center">PTS</span><span style="text-align:center">J</span><span style="text-align:center">G</span>'
              f'<span style="text-align:center">N</span><span style="text-align:center">P</span><span style="text-align:right">DIFF</span></div>')
        for r in base.classement(lieu).itertuples():
            nb = len(base.clubs)
            zone = RED if (lieu == "tous" and r.Rg <= C.NB_PLAYOFFS) else (INK if (lieu == "tous" and r.Rg > nb - C.NB_DESCENTE) else None)
            o.lien(f'<div style="display: grid; {grid}; gap: 6px; align-items: center; padding: 10px 12px; border-bottom: 1px solid {LINE}; background: {PAPER}; '
                   f'{"box-shadow: inset 4px 0 0 " + zone if zone else ""}"><span style="font-family: {COND}; font-weight: 700">{r.Rg}</span>{ui.logo_or_badge(r.club, 24, 8)}'
                   f'<span style="font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis">{e(NOMS[r.club])}</span>'
                   f'<span style="display: inline-block; background: {INK}; color: #fff; border-radius: 6px; text-align: center; font-family: {SERIF}; font-size: 17px; line-height: 1.2; padding: 2px 0">{r.Pts}</span>'
                   + "".join(f'<span style="font-family: {COND}; color: {MUTED}; text-align: center">{v}</span>' for v in (r.J, r.G, r.N, r.P))
                   + f'<span style="font-family: {COND}; text-align: right">{r.Diff:+d}</span></div>',
                   "club", id=r.club)
        leg = lambda c, t: f'<span style="display: inline-flex; align-items: center; gap: 6px"><span style="width: 4px; height: 14px; background: {c}"></span>{t}</span>'
        o.add(f'<div style="display: flex; flex-wrap: wrap; gap: 14px; padding: 12px 16px 4px; font-size: 12px; color: {MUTED}">'
              f'{leg(RED, f"Top {C.NB_PLAYOFFS} : play-offs")}{leg(INK, f"{C.NB_DESCENTE} derniers : descente en D2")}</div>'
              f'<div style="padding: 4px 16px; font-size: 12px; color: {MUTED}">Départage : confrontations directes (points puis différence), puis différence générale, buts marqués.</div>')
    elif vue == "decisifs":
        d = contexte.classer_decisifs(STATS)
        o.add(f'<div style="padding: 10px 16px 0; font-size: 12px; color: {MUTED}">But décisif : le dernier but du vainqueur dans un match gagné d’un but, ou le dernier but d’un match nul. Points rapportés : 3 par but ou passe sur un but de la victoire, 1 sur un but du nul. '
              f'À égalité : le plus de buts de la victoire, puis le but le plus tardif.</div>'
              f'<div style="margin-top: 10px; border-top: 1px solid {LINE}"></div>')
        for _, r in d.iterrows():
            sous = (f"{int(r.Dec_V)} victoire{'s' if r.Dec_V > 1 else ''} · {int(r.Dec_N)} nul{'s' if r.Dec_N > 1 else ''} · {int(r.Pts_rapportes)} pt{'s' if r.Pts_rapportes > 1 else ''}") + (f" · {int(r.PD_dec)} passe{'s' if r.PD_dec > 1 else ''} déc." if r.PD_dec else "")
            o.lien(ui.rank_row(int(r.rang), r.joueur, "", int(r.Decisifs), r.rang == 1, sous_html=f"{ui.lien_club(r.club, e(NOMS.get(r.club, r.club)))} · {sous}"),
                   "joueur", id=r.id_joueur)
    else:
        col, tri = {"buteurs": ("Buts", ["Buts", "Passes"]), "passeurs": ("Passes", ["Passes", "Buts"]), "bp": ("B+P", ["B+P", "Buts"])}[vue]
        d = STATS[STATS[col] > 0].sort_values(tri + ["joueur"], ascending=[False, False, True])
        o.add(f'<div style="margin-top: 12px; border-top: 1px solid {LINE}"></div>')
        rang, prev = 0, None
        for i, (_, r) in enumerate(d.iterrows(), 1):
            v = int(r[col])
            rang = i if v != prev else rang
            prev = v
            o.lien(ui.rank_row(rang, r.joueur, "", v, rang == 1, sous_html=f"{ui.lien_club(r.club, e(NOMS.get(r.club, r.club)))} · {r.Buts} b · {r.Passes} p"), "joueur", id=r.id_joueur)
    pieds(o)


# ================================================================== CLUBS
def page_clubs():
    topnav("club")
    o = Sortie()
    entete(o, "Clubs", "D1 Futsal")
    o.add('<div style="height: 16px"></div>')
    clubs = CLASSEMENT.sort_values("club")
    for k in range(0, len(clubs), 2):
        paire = []
        for r in clubs.iloc[k:k + 2].itertuples():
            paire.append((f'<div style="display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 16px 8px; background: {PAPER}; border: 1.5px solid {INK}; border-radius: 12px">'
                          f'{ui.logo_or_badge(r.club, 48, 12)}<span style="font-weight: 700; text-align: center">{e(NOMS[r.club])}</span>'
                          f'<span style="font-family: {COND}; font-size: 12px; color: {MUTED}">{r.Rg}{ui.ordinal(r.Rg)} · {r.Pts} pts</span></div>', "club", {"id": r.club}))
        o.rangee(paire, style="grid")
    pieds(o)


def page_club():
    topnav("club")
    o = Sortie()
    club = qp.get("id")
    if club not in NOMS:
        entete(o, "Club", retour=("clubs", {})); o.add(ui.section(ui.empty("Club introuvable."))); o.fin(); return
    onglet = param_choix("onglet", ["resume", "contexte", "effectif", "buts", "matchs"], "resume")
    s = base.stats_club(club)
    cl = s["classement"]
    info = base.clubs.set_index("club_court").loc[club]
    meta = " · ".join(x for x in [info.get("salle"), f"Coach {info.get('coach')}" if isinstance(info.get("coach"), str) else None] if isinstance(x, str) and x)
    entete(o, "Club", retour=("clubs", {}))
    o.add(ui.bande_club(club, 8) + f'<section style="background: {INK}; color: #fff; padding: 18px 16px 16px"><div style="display: flex; align-items: center; gap: 14px">'
          f'{ui.logo_or_badge(club, 64, 14, False, lien=False)}<div><div style="font-family: {SERIF}; font-size: 30px; line-height: 1">{e(NOMS[club])}</div>'
          + (f'<div style="font-size: 13px; color: #D9D2C6; margin-top: 6px">{e(meta)}</div>' if meta else "") + "</div></div>"
          f'<div style="display: flex; gap: 8px; margin-top: 16px">'
          f'<div style="flex: 1; border: 1.5px solid #fff; border-radius: 10px; padding: 10px"><div style="font-family: {SERIF}; font-size: 30px; line-height: 1">{cl["Rg"]}<sup style="font-size: 14px">{ui.ordinal(cl["Rg"])}</sup></div><div style="font-family: {COND}; font-size: 11px; letter-spacing: 0.08em; color: #D9D2C6">CLASSEMENT</div></div>'
          f'<div style="flex: 1; border: 1.5px solid #fff; border-radius: 10px; padding: 10px"><div style="font-family: {SERIF}; font-size: 30px; line-height: 1">{cl["Pts"]}</div><div style="font-family: {COND}; font-size: 11px; letter-spacing: 0.08em; color: #D9D2C6">POINTS</div></div>'
          f'<div style="flex: 1; background: {RED}; border-radius: 10px; padding: 10px"><div style="font-family: {SERIF}; font-size: 30px; line-height: 1">{cl["BP"]}-{cl["BC"]}</div><div style="font-family: {COND}; font-size: 11px; letter-spacing: 0.08em">BUTS POUR-CONTRE</div></div></div>'
          + (f'<div style="font-size: 12px; color: #D9D2C6; margin-top: 8px">Meilleure défense de D1</div>' if CLASSEMENT.BC.min() == cl["BC"] else "") + "</section>")
    onglets(o, "club", {"id": club}, [("resume", "Résumé"), ("contexte", "Contexte"), ("effectif", "Effectif"), ("buts", "Buts"), ("matchs", "Matchs")], onglet)
    if onglet == "resume":
        o.add(ui.section(ui.kicker("Forme") + '<div style="display: flex; gap: 6px; margin-top: 10px">' + blocs.forme_survol(cl["forme"], contexte.matchs_du_club(CTX["dr"], club, NOMS), 30) + "</div>", pad="16px 16px 0"))
        o.add(ui.section(ui.kicker("Compo type") + '<div style="margin-top: 10px">' + site_ordi.pitch(club, mobile=True) + "</div>"))
        o.add(ui.section(ui.kicker("Buts par tranche de 5 min") + '<div style="margin-top: 10px">' + blocs.SURVOL_CSS + ui.tranches_miroir(s["tranches_marques"], s["tranches_encaisses"], blocs.bulles_tranches(base.buts, ORIG, club, NOMS)) + "</div>"))
        o.add(ui.section(ui.kicker("Joueurs clés"), pad="22px 16px 4px"))
        top = STATS[STATS.club == club].sort_values(["B+P", "Buts"], ascending=False).head(5)
        for i, (_, r) in enumerate(top.iterrows(), 1):
            o.lien(ui.rank_row(i, r.joueur, f"{r.Buts} but{'s' if r.Buts > 1 else ''} · {r.Passes} passe{'s' if r.Passes > 1 else ''}", r["B+P"], i == 1), "joueur", id=r.id_joueur)
    elif onglet == "contexte":
        ctx = contexte.contexte_club(CTX["dr"], base.buts, club)
        du = contexte.duos(base.buts, club)
        o.add(ui.section(ui.kicker("Évolution au classement") + '<div style="margin-top: 10px">'
                         + blocs.courbe_rangs(CTX["rangs"][club], len(base.clubs), 360, 160, C.NB_PLAYOFFS, C.NB_DESCENTE, contexte.matchs_du_club(CTX["dr"], club, NOMS)) + "</div>", pad="16px 16px 0"))
        o.add(ui.section(ui.kicker(f"Contexte : {NOMS[club]} vs D1") + '<div style="margin-top: 12px">'
                         + blocs.contexte_club(ctx, du.iloc[0] if len(du) else None, mobile=True) + "</div>"))
    elif onglet == "effectif":
        st_ = STATS.set_index("id_joueur")
        o.add(ui.section(ui.kicker("Effectif") + f'<div style="display: grid; grid-template-columns: 30px minmax(0,1fr) 34px 34px; gap: 8px; padding: 10px 0 6px; border-bottom: 2px solid {INK}; '
                         f'font-family: {COND}; font-weight: 700; font-size: 11px; color: {MUTED}"><span>N°</span><span>JOUEUR</span><span style="text-align:center">B</span><span style="text-align:center">P</span></div>', pad="16px 16px 0"))
        for r in JOUEURS[JOUEURS.club_court == club].itertuples():
            bts, pas = int(st_.Buts.get(r.id_joueur, 0)), int(st_.Passes.get(r.id_joueur, 0))
            poste = r.poste if isinstance(getattr(r, "poste", None), str) else ""
            num = str(r.numero).replace(".0", "") if pd.notna(getattr(r, "numero", None)) else ""
            o.lien(f'<div style="display: grid; grid-template-columns: 30px minmax(0,1fr) 34px 34px; gap: 8px; align-items: center; padding: 10px 16px; border-bottom: 1px solid {LINE}">'
                   f'<span style="font-family: {COND}; color: {MUTED}">{e(num)}</span><span><span style="display: block; font-weight: 600">{e(r.nom_affiche)}</span>'
                   f'<span style="font-size: 12px; color: {MUTED}">{e(poste)}</span></span><span style="font-family: {SERIF}; font-size: 17px; text-align: center">{bts}</span>'
                   f'<span style="font-family: {SERIF}; font-size: 17px; text-align: center; color: {MUTED}">{pas}</span></div>', "joueur", id=r.id_joueur)
    elif onglet == "buts":
        for titre, orig, pad in [("Comment le club marque", s["origines"], "16px 16px 0"), ("Comment le club encaisse", s["origines_encaisses"], "22px 16px 0")]:
            o.add(ui.section(ui.kicker(titre) + '<div style="margin-top: 12px">'
                             + ui.hbars([(ORIG.get(k, k), v, RED if i == 0 else INK) for i, (k, v) in enumerate(orig.items())], max(orig.values()) if orig else 1) + "</div>", pad=pad))
    else:
        o.add(ui.section(ui.kicker("Matchs"), pad="16px 16px 4px"))
        for r in s["matchs"].itertuples():
            home = r.dom == club
            od, oe = ui.score_officiel(r)
            f_, a_ = (od, oe) if home else (oe, od)
            opp = r.ext if home else r.dom
            res = "V" if f_ > a_ else ("N" if f_ == a_ else "D")
            o.lien(f'<div style="display: flex; align-items: center; gap: 10px; padding: 10px 16px; border-bottom: 1px solid {LINE}">'
                   f'<span style="font-family: {COND}; font-weight: 700; color: {MUTED}; width: 26px">J{r.journee}</span><span style="font-family: {COND}; font-size: 12px; color: {MUTED}; width: 28px">{"DOM" if home else "EXT"}</span>'
                   f'{ui.logo_or_badge(opp, 24, 8)}<span style="flex: 1; font-weight: 600">{ui.lien_club(opp, e(NOMS[opp]))}</span><span style="font-family: {SERIF}; font-size: 18px">{f_}-{a_}</span>{ui.form_chip(res, 22)}</div>',
                   "match", j=r.journee, dom=r.dom)
    pieds(o)


def section_analyses(o: Sortie, i, club, mj):
    """Matchs analysés d'un joueur : jamais additionnés aux totaux de saison. Puis ses matchs avec l'Équipe de France."""
    _section_d1(o, i, club, mj)
    edf_pages.section_joueur(dict(mobile=not ORDI, E=EDF), o, i)


def _section_d1(o: Sortie, i, club, mj):
    lignes = analyse.lignes_joueur(ANALYSES, i)
    if not lignes:
        return
    o.add(ui.section(ui.kicker(f"Matchs analysés · {len(lignes)} sur {mj}") + f'<div style="font-size: 13px; color: {MUTED}; margin-top: 8px">'
                     f'Stats détaillées des matchs diffusés et analysés. Elles ne sont pas ajoutées aux totaux de saison.</div>'
                     + blocs.cumul_analyses(lignes), pad="22px 0 0" if ORDI else "22px 16px 0"))
    for j, dom, k, jr in lignes:
        m = base.matchs[(base.matchs.journee == j) & (base.matchs.dom == dom)].iloc[0]
        adv = m.ext if k == 0 else m.dom
        score = "{}-{}".format(*ui.score_officiel(m))
        o.lien(f'<div style="padding: 0 {"16px" if not ORDI else "0"}">' + analyse.carte_joueur_match(j, "DOM" if k == 0 else "EXT", NOMS[adv], score, jr) + "</div>",
               "match", j=j, dom=dom, onglet="rapport", eq=k)


# ================================================================== JOUEURS
def page_joueurs():
    topnav("joueur")
    o = Sortie()
    entete(o, "Joueurs", "Recherche")
    o.flush()
    # la recherche couvre tous les joueurs, y compris ceux sans but ni passe
    tous = JREF.reset_index()[["id_joueur", "nom_affiche", "nom_base", "club_court"]].rename(columns={"nom_affiche": "joueur", "club_court": "club"})
    tous = tous.merge(STATS[["id_joueur", "Buts", "Passes", "B+P"]], on="id_joueur", how="left").fillna({"Buts": 0, "Passes": 0, "B+P": 0})
    tous[["Buts", "Passes", "B+P"]] = tous[["Buts", "Passes", "B+P"]].astype(int)
    tous["texte"] = tous.joueur.astype(str) + " " + tous.nom_base.astype(str)
    tous = tous.sort_values(["B+P", "joueur"], ascending=[False, True])
    with st.container(key="pad-recherche"):
        q = recherche.champ([(r.joueur, NOMS.get(r.club, r.club), r.texte) for r in tous.itertuples()], key="rech-mobile")
    if q:
        d = tous[[recherche.correspond(q, t) for t in tous.texte]]
    else:
        d = STATS.sort_values(["B+P", "Buts"], ascending=False).head(30)
    o.add(ui.section(ui.kicker("Résultats" if q else "Buts + passes"), pad="10px 16px 6px"))
    for i, (_, r) in enumerate(d.iterrows(), 1):
        o.lien(ui.rank_row(i, r.joueur, "", r["B+P"], sous_html=f"{ui.lien_club(r.club, e(NOMS.get(r.club, r.club)))} · {r.Buts} b · {r.Passes} p"), "joueur", id=r.id_joueur)
    if q and d.empty:
        o.add(ui.section(ui.empty("Aucun joueur trouvé.")))
    pieds(o)


def page_joueur():
    topnav("joueur")
    o = Sortie()
    i = qp.get("id")
    if i not in JREF.index:
        entete(o, "Joueur", retour=("joueurs", {})); o.add(ui.section(ui.empty("Joueur introuvable."))); o.fin(); return
    j = JREF.loc[i]
    club = j.club_court
    onglet = param_choix("onglet", ["resume", "buts", "passes"], "resume")
    s = STATS.set_index("id_joueur").loc[i] if i in set(STATS.id_joueur) else None
    bj = base.buts_off[base.buts_off.id_buteur == i].sort_values(["journee", "minute"])
    pj = base.buts_off[base.buts_off.id_passeur == i].sort_values(["journee", "minute"])
    num = f"N° {int(j.numero)}" if pd.notna(j.get("numero")) else None
    poste = j.get("poste") if isinstance(j.get("poste"), str) else None
    sur = " · ".join(x for x in [num, poste] if x)
    entete(o, "Joueur", retour=("joueurs", {}))
    o.add(f'<section style="padding: 16px; display: flex; gap: 14px; align-items: center; background: {PAPER}; border-bottom: 1px solid {LINE}">{ui.photo(i)}'
          f'<div style="flex: 1; min-width: 0">' + (f'<div style="font-family: {COND}; font-weight: 700; font-size: 12px; letter-spacing: 0.12em; color: {RED}">{e(sur)}</div>' if sur else "")
          + f'<div style="font-family: {SERIF}; font-size: 28px; line-height: 1.02; margin-top: 4px">{e(j.nom_affiche)}</div></div></section>')
    o.lien(f'<div style="display: flex; align-items: center; gap: 8px; padding: 10px 16px; background: {PAPER}; border-bottom: 1px solid {LINE}; font-weight: 600">'
           f'{ui.logo_or_badge(club, 24, 8)}{e(NOMS.get(club, club))}<span style="margin-left: auto">{ui.icon("chev", 16, MUTED)}</span></div>', "club", id=club)
    onglets(o, "joueur", {"id": i}, [("resume", "Résumé"), ("buts", "Buts"), ("passes", "Passes")], onglet)
    if onglet == "resume":
        nb, npas = len(bj), len(pj)
        rang = int((STATS.Buts > nb).sum()) + 1
        mj = int(CLASSEMENT.set_index("club").J.get(club, 0))
        o.add(ui.section(f'<div style="display: flex; align-items: flex-end; gap: 14px"><div style="font-family: {SERIF}; font-size: 96px; line-height: 0.85; color: {RED}">{nb}</div>'
                         f'<div style="padding-bottom: 6px"><div style="font-family: {COND}; font-weight: 700; font-size: 16px; letter-spacing: 0.1em">BUT{"S" if nb > 1 else ""}</div>'
                         f'<div style="font-size: 13px; color: {MUTED}">{ui.rang_buteur(rang, nb, int((STATS.Buts == nb).sum()) > 1)}</div></div></div>'
                         + ui.tiles(ui.tile(npas, "passes déc.", "dark"), ui.tile(nb + npas, "buts + passes"), ui.tile(int(s.Pct_buts_club) if s is not None else 0, "% buts du club")),
                         pad="16px 16px 0"))
        if nb:
            o.add(ui.section(blocs.buts_qui_comptent(s, int(bj.ouverture.sum()), int((bj.periode == 1).sum()), int((bj.periode == 2).sum()), 28,
                                                     contexte.liste_decisifs(base.buts_off, i), NOMS)))
            o.add(ui.section(ui.kicker("Quand il marque") + f'<div style="margin-top: 10px">{blocs.frise_buts(bj, NOMS, ORIG)}</div>'))
            og = bj.origine_but.value_counts()
            o.add(ui.section(ui.kicker("Comment il marque") + '<div style="margin-top: 12px">'
                             + ui.hbars([(ORIG.get(k, k), int(v), RED if n == 0 else INK) for n, (k, v) in enumerate(og.items())], int(og.max())) + "</div>"))
        elif s is not None and s.PD_dec:     # passeur sans but : ses passes décisives sur des buts décisifs
            o.add(ui.section(ui.kicker("Passes sur des buts décisifs")
                             + f'<div style="font-size: 13px; margin-top: 8px"><b>{int(s.Pts_rapportes)} points rapportés</b> par ses passes</div>'
                             + blocs.detail_decisifs(contexte.liste_decisifs(base.buts_off, i), NOMS)))
        if npas:
            c = pj.groupby("buteur").size().sort_values(ascending=False)
            o.add(ui.section(ui.kicker("Ses passes pour") + '<div style="margin-top: 12px">' + ui.hbars([(k, int(v), INK) for k, v in c.items()], int(c.max()), label_w=170) + "</div>"))
        duo = contexte.duo_joueur(base.buts_off, i)
        if duo:
            o.add(ui.section(blocs.duo_favori(duo), pad="0 16px"))
        section_analyses(o, i, club, mj)
    else:
        d = bj if onglet == "buts" else pj
        lib = "buts" if onglet == "buts" else "passes décisives"
        o.add(ui.section(ui.kicker(f"{len(d)} {lib}"), pad="16px 16px 4px"))
        for r in d.itertuples():
            home = r.club_marque == r.club_dom
            opp = r.club_ext if home else r.club_dom
            detail = ((f"passe {ui.lien_joueur(r.id_passeur, e(r.passeur))}" if isinstance(r.passeur, str) else "sans passe") if onglet == "buts"
                      else f"but {ui.de(r.buteur)}{ui.lien_joueur(r.id_buteur, e(r.buteur))}")
            o.lien(f'<div style="display: grid; grid-template-columns: 30px 38px minmax(0,1fr) 44px; align-items: center; gap: 8px; padding: 10px 16px; border-bottom: 1px solid {LINE}">'
                   f'<span style="font-family: {COND}; font-weight: 700; color: {MUTED}">J{r.journee}</span><span style="font-family: {COND}; font-weight: 700; color: {RED}">{r.minute}\u2019</span>'
                   f'<span><span style="display: block; font-weight: 600">vs {ui.lien_club(opp, e(NOMS[opp]))}</span><span style="font-size: 12px; color: {MUTED}">{e(lib_origine(r.origine_but))} · {detail}</span></span>'
                   f'<span style="font-family: {SERIF}; font-size: 17px; text-align: right">{r.score_dom_apres}-{r.score_ext_apres}</span></div>', "match", j=r.journee, dom=r.club_dom)
        if d.empty:
            o.add(ui.section(ui.empty("Rien pour l\u2019instant.")))
    pieds(o)


# ================================================================== MÉTHODO & CONTRÔLE
def page_methodo():
    topnav("")
    o = Sortie()
    lig = base.stats_ligue()
    p = lambda t: f'<p style="font-size: 14px; line-height: 1.55">{t}</p>'
    entete(o, "Méthodologie", retour=("une", {}))
    o.add(ui.section(ui.kicker("Les données") + '<div style="margin-top: 10px">'
          + p("Données parties des feuilles de match officielles de la FFF, puis vérifiées et complétées à la vidéo par Victor Geoffroy. Ce site n’est pas un site officiel. "
              "Chaque but est saisi avec sa minute, son score, son buteur, son passeur et la phase de jeu qui l\u2019a amené.")
          + p("Avant chaque mise en ligne, des contrôles automatiques vérifient l\u2019enchaînement des scores, la cohérence buteur/passeur et le rattachement "
              "de chaque joueur à un seul club. Si un contrôle échoue, rien n\u2019est publié.")
          + p("Les passes décisives sont toutes relevées. Quand un but est noté sans passe, c’est qu’il n’y a pas eu de passe décisive : action individuelle, ballon repoussé, but contre son camp.")
          + p("Classement : 3 points la victoire, 1 le nul. À égalité de points : confrontations directes (points puis différence de buts), puis différence de buts générale, puis buts marqués (règlement FFF).")
          + "".join(p(t) for t in blocs.DEFINITIONS)
          + p("Crédits : clubs, joueurs, FFF. Photos et logos avec l\u2019accord de leurs auteurs.") + "</div>"
          + ui.tiles(ui.tile(lig["nb_buts"], "buts saisis", "red"), ui.tile(lig["nb_matchs"], "matchs"), ui.tile(f'{lig["part_avec_passe"]} %', "marqués sur passe décisive")), pad="16px 16px 0"))
    o.add(ui.footer())
    o.fin()
    bascule()


def page_controle():
    """Page privée : /controle?cle=... (clé dans les Secrets Streamlit)."""
    o = Sortie()
    try:
        cle = st.secrets["CLE_ADMIN"]
    except Exception:
        cle = None
    if not cle or qp.get("cle") != cle:
        entete(o, "Accès refusé"); o.fin(); return
    rows = "".join(f'<div style="padding: 8px 0; border-bottom: 1px solid {LINE}; font-size: 13px"><b style="color: {RED if a.niveau == "BLOQUANT" else INK}">{a.niveau}</b> · {e(a.source)} · {e(a.message)}</div>'
                   for a in base.anomalies + ANOM_RAPPORTS + EDF["anomalies"]) or ui.empty("Aucune anomalie.")
    st.html(visites.SCRIPT_MOI, unsafe_allow_javascript=True)     # cet appareil = Victor : ses visites ne sont plus comptées
    entete(o, "Contrôle des données")
    section_visites(o)
    o.add(ui.section(ui.kicker(f"{len(base.anomalies) + len(ANOM_RAPPORTS) + len(EDF['anomalies'])} anomalie(s)") + rows
                     + ui.kicker(f"Rapports publiés : {len(RAPPORTS)}", mt=22) + "".join(
                         f'<div style="padding: 6px 0; font-size: 13px">J{k[0]} · {e(NOMS[k[1]])} · {e(os.path.basename(v))}</div>' for k, v in sorted(RAPPORTS.items())),
                     pad="16px 16px 0"))
    o.add(ui.section(ui.kicker("Textes à valider") + f'<p style="font-size: 13px; color: {MUTED}">Relis, corrige directement dans la case, '
                     f'coche « Publier » pour les textes que tu acceptes, puis enregistre. Un texte non coché n\u2019est jamais affiché.</p>'))
    o.flush()
    if not base.bloquant:
        import editeur_textes
        with st.container(key="editeur"):
            editeur_textes.editeur(base, lambda j: base.classement(jusqua=j))
    o.fin()


def section_visites(o: Sortie):
    """Page contrôle : chiffres de fréquentation (hors visites de Victor et des robots)."""
    v, etat = visites.toutes()
    m = visites._memoire()
    ligne = lambda a, b, c="", d="": (f'<div style="display: grid; grid-template-columns: minmax(0,1.6fr) 70px 70px 70px; gap: 8px; padding: 7px 0; border-bottom: 1px solid {LINE}; font-size: 13px">'
                                       f'<span>{a}</span><span style="text-align: right; font-weight: 700">{b}</span><span style="text-align: right">{c}</span><span style="text-align: right; color: {MUTED}">{d}</span></div>')
    h = ui.kicker("Visites du site")
    if etat:
        h += f'<div style="font-size: 12px; color: {RED}; margin-top: 8px">{e(etat)}</div>'
    if v.empty:
        o.add(ui.section(h + ui.empty("Pas encore de visite enregistrée (tes visites et celles des robots ne comptent pas)."), pad="16px 16px 0"))
        return
    jour = datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d")
    par_jour = v.groupby("date").agg(visiteurs=("visiteur", "nunique"), pages=("page", "size"), mobile=("appareil", lambda x: round(100 * (x == "mobile").mean()))).sort_index(ascending=False)
    auj = par_jour.loc[jour] if jour in par_jour.index else None
    h += ui.tiles(ui.tile(int(auj.visiteurs) if auj is not None else 0, "visiteurs aujourd’hui", "red"),
                  ui.tile(int(par_jour.visiteurs.sum()), "visiteurs depuis le début", "dark"), ui.tile(len(v), "pages vues"))
    h += (f'<div style="font-size: 12px; color: {MUTED}; margin-top: 8px">Visiteur = un appareil sur une journée (anonyme). Tes visites et les robots ne sont pas comptés. '
          f'{len(m["lignes"])} visite(s) en attente d’envoi à GitHub.</div>')
    h += ui.kicker("Par jour", mt=20) + ligne("<b>Jour</b>", "Visiteurs", "<b>Pages</b>", "Mobile")
    for d, r in par_jour.head(21).iterrows():
        h += ligne(e(d), int(r.visiteurs), int(r.pages), f"{int(r.mobile)} %")

    RUBRIQUES = {"une": "La Une", "matchs": "Matchs", "match": "Fiches match", "classements": "Classements", "clubs": "Clubs", "club": "Fiches club",
                 "joueurs": "Joueurs / Statistiques", "joueur": "Fiches joueur", "methodo": "Méthodologie", "edf": "Équipe de France", "edfmatch": "Équipe de France · match"}

    def nom_fiche(page, fiche):
        if page == "joueur":
            return f"Joueur · {JREF.at[fiche, 'nom_affiche'] if fiche in JREF.index else fiche}"
        if page == "club":
            return f"Club · {NOMS.get(fiche, fiche)}"
        if page == "match" and "-" in fiche:
            j, dom = fiche.split("-", 1)
            mm = base.matchs[(base.matchs.journee.astype(str) == j[1:]) & (base.matchs.dom == dom)]
            return f"Match · {j} {NOMS.get(dom, dom)}-{NOMS.get(mm.ext.iloc[0], mm.ext.iloc[0])}" if len(mm) else f"Match · {fiche}"
        lib = {"une": "La Une", "matchs": "Matchs", "classements": "Classements", "clubs": "Clubs", "joueurs": "Joueurs / Statistiques",
               "methodo": "Méthodologie", "edf": "Équipe de France", "edfmatch": "Équipe de France · match"}.get(page, page)
        return lib + (f" · {fiche}" if fiche and page not in ("une",) else "")
    top = v.groupby(["page", "fiche"]).agg(vues=("page", "size"), visiteurs=("visiteur", "nunique")).reset_index().sort_values("vues", ascending=False)
    h += ui.kicker("Pages les plus vues", mt=20) + ligne("<b>Page</b>", "Vues", "<b>Visiteurs</b>", "")
    for r in top.head(20).itertuples():
        h += ligne(e(nom_fiche(r.page, r.fiche)), int(r.vues), int(r.visiteurs))
    rub = v.groupby("page").size().sort_values(ascending=False)
    h += ui.kicker("Par rubrique", mt=20) + "".join(ligne(e(RUBRIQUES.get(k, k)), int(n), f"{round(100 * n / len(v))} %") for k, n in rub.items())
    o.add(ui.section(h, pad="16px 16px 0"))
    # sauvegarde manuelle : toutes les visites (GitHub + en attente) en fichier, au cas où le site redémarrerait sans clé GitHub
    o.flush()
    with st.container(key="pad-visites-csv"):
        st.download_button("Télécharger toutes les visites (CSV)", v.to_csv(index=False).encode("utf-8"),
                           file_name=f"visites_{datetime.now(ZoneInfo('Europe/Paris')).strftime('%Y-%m-%d_%Hh%M')}.csv", mime="text/csv")


def page_maintenance():
    o = Sortie()
    entete(o, "D1 Futsal", "Mise à jour en cours")
    o.add(ui.section(ui.empty("Les données de la journée sont en cours de vérification. Revenez dans quelques minutes.")))
    o.fin()


# ================================================================== routage
# ================================================================== ÉQUIPE DE FRANCE
def _F_mobile():
    def haut(o, titre, sous, retour):
        topnav("edf")
        entete(o, titre, sous, retour=retour)
    return dict(mobile=True, E=EDF, qp=qp, choix=param_choix, bouton_pdf=bouton_pdf, haut=haut, onglets=onglets, bas=pieds)


def page_edf():
    edf_pages.page_liste(_F_mobile())


def page_edf_match():
    edf_pages.page_match(_F_mobile())


DEFS = [("une", page_une, "La Une", ""), ("matchs", page_matchs, "Matchs", "matchs"), ("match", page_match, "Match", "match"),
        ("classements", page_classements, "Classements", "classements"), ("clubs", page_clubs, "Clubs", "clubs"),
        ("club", page_club, "Club", "club"), ("joueurs", page_joueurs, "Joueurs", "joueurs"), ("joueur", page_joueur, "Joueur", "joueur"),
        ("methodo", page_methodo, "Méthodologie", "methodo"), ("controle", page_controle, "Contrôle", "controle"),
        ("edf", page_edf, "Équipe de France", "edf"), ("edfmatch", page_edf_match, "Équipe de France", "edf-match")]

if base.bloquant:
    # aucune donnée publiée tant qu'un contrôle bloquant n'est pas levé (sauf la page contrôle)
    DEFS = [(n, f if n == "controle" else page_maintenance, t, u) for n, f, t, u in DEFS]

site_ordi.init(base=base, joueurs=JOUEURS, textes=TEXTES, noms=NOMS, jref=JREF, classement=CLASSEMENT, stats=STATS, derniere=DERNIERE,
               journees=base.journees, rapports=RAPPORTS, analyses=ANALYSES, bouton_pdf=bouton_pdf, section_analyses=section_analyses, orig=ORIG, lib_origine=lib_origine, param=param_int, choix=param_choix,
               afficher_rapport=afficher_rapport, bascule=bascule, edf=EDF, ctx=CTX)


def _version(nom, fonction):
    """Même adresse pour les deux versions : la page ordinateur si elle existe, sinon la page mobile."""
    def page():
        # Un lien vers la même page (onglet, pastille, tri) ne met pas l'adresse à jour : on la réécrit,
        # sinon la première saisie dans un champ repart des anciens paramètres (ex. Statistiques -> Joueurs).
        st.query_params.from_dict(dict(qp))
        if nom != "controle":
            nav.suivre(nom, dict(qp))
            visites.noter(nom, dict(qp), ORDI)     # compteur de visites (jamais bloquant), voir visites.py
        if ORDI and not base.bloquant and nom in site_ordi.PAGES_ORDI:
            site_ordi.PAGES_ORDI[nom]()
        else:
            fonction()
    page.__name__ = f"page_{nom}"
    return page


for nom, fonction, titre, chemin in DEFS:
    kwargs = {"default": True} if nom == "une" else {"url_path": chemin}
    nav.PAGES[nom] = st.Page(_version(nom, fonction), title=f"{titre} · D1 Futsal", **kwargs)

st.navigation(list(nav.PAGES.values()), position="hidden").run()
