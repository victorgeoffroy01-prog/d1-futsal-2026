"""
Rapports club (niveau Complet) : PDF A4 aux couleurs du club + données JSON, produits par le générateur.

Dépôt : dossier rapport/club/, deux fichiers par match, même nom :
    J09_ARTISTES-MTP_club.pdf   (le rapport envoyé au club)
    J09_ARTISTES-MTP_club.json  (les chiffres, relus et contrôlés ici)
Rien n'est publié tant qu'un contrôle bloquant n'est pas levé (même règle que les rapports de match).
"""
from __future__ import annotations
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

import controles
import rapports

DOSSIER = Path(__file__).parent / "rapport" / "club"
MOTIF = re.compile(r"^J(\d{1,2})_(.+?)-(.+?)_club\.json$", re.IGNORECASE)


def _sa(t) -> str:
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().upper()
    return " ".join(re.sub(r"[^A-Z0-9 ]", " ", t).split())


def _meme_joueur(nom_rapport, nom_base) -> bool:
    a, b = _sa(nom_rapport), _sa(nom_base)
    # même nom, ou nom du rapport contenu mot pour mot dans le nom complet (DEL MORAL / PABLO MARIA DEL MORAL JIMENEZ)
    return bool(a) and bool(b) and (f" {a} " in f" {b} " or f" {b} " in f" {a} ")


def _minute(m) -> int | None:
    m = re.match(r"\s*(\d+)", str(m))
    return int(m.group(1)) if m else None


def controler(d: dict, buts_match, score_fichier: tuple[int, int]) -> tuple[list[str], list[str]]:
    """(bloquants, alertes). score_fichier = (buts du club, buts de l'adversaire) d'après le fichier buts."""
    bl, al = [], []
    A, B = d["A"], d["B"]
    club, adv = d["club"], d["adv"]
    if tuple(d["score"]) != tuple(score_fichier):
        bl.append(f"score {d['score'][0]}-{d['score'][1]}, fichier buts {score_fichier[0]}-{score_fichier[1]}")
    for nom, S in ((club, A), (adv, B)):
        if S["cadres"] + S["hc"] + S["contres"] != S["tirs"]:
            bl.append(f"{nom} : cadrés + hors cadre + contrés ≠ tirs ({S['tirs']})")
        if S["buts"] > S["cadres"]:
            bl.append(f"{nom} : {S['buts']} buts pour {S['cadres']} tirs cadrés")
    # duels : l'attaque de l'un est la défense de l'autre
    for x, y, lib in ((A["duels_off"], B["duels_def"], f"duels offensifs {club}"), (A["duels_def"], B["duels_off"], f"duels défensifs {club}")):
        if x[1] != y[1] or x[0] + y[0] != x[1]:
            bl.append(f"{lib} {x[0]}/{x[1]} contre {y[0]}/{y[1]} en face : les duels ne s'équilibrent pas")
    if A["duels_g"] != A["duels_off"][0] + A["duels_def"][0] or A["duels_t"] != A["duels_off"][1] + A["duels_def"][1]:
        bl.append(f"{club} : total des duels ≠ offensifs + défensifs")
    if A["fautes_commises"] != B["fautes_subies"] or B["fautes_commises"] != A["fautes_subies"]:
        bl.append("fautes commises d'une équipe ≠ fautes subies de l'autre")
    for nom, S in ((club, A), (adv, B)):
        if S["coups_francs"] != S["fautes_subies"]:
            al.append(f"{nom} : {S['coups_francs']} coups francs pour {S['fautes_subies']} fautes subies, vérifier l'exception "
                      "(penalty, jet franc, avantage, coup franc indirect sans faute)")
    # joueurs + gardiens = totaux du club
    J, G = d["joueurs"], d["gardiens"]
    sommes = [("tirs", "tirs", None), ("cadres", "cadres", None), ("buts", "buts", None), ("pertes", "pertes", "pertes"),
              ("recup", "recup", "recup"), ("inter", "inter", "inter")]
    for cle, cj, cg in sommes:
        s = sum(j.get(cj) or 0 for j in J) + sum(g.get(cg) or 0 for g in G if cg)
        if s != A[cle]:
            bl.append(f"{club} : {cle}, somme des joueurs {s}, total {A[cle]}")
    pl = sum(j.get("pl") or 0 for j in J) + sum((g.get("pl_jeu") or 0) + (g.get("rel_tot") or 0) - (g.get("rel_ok") or 0) for g in G)
    if pl != A["passes_loupees"]:
        bl.append(f"{club} : passes loupées, somme des joueurs {pl}, total {A['passes_loupees']}")
    for j in J:
        if (j.get("buts") or 0) > (j.get("cadres") or 0):
            bl.append(f"{j['nom']} : {j['buts']} but(s) pour {j['cadres']} tir(s) cadré(s)")
    if G:
        if sum(g["subis"] for g in G) != B["cadres"]:
            bl.append(f"gardiens : {sum(g['subis'] for g in G)} tirs subis, {adv} {B['cadres']} tirs cadrés")
        if sum(g["buts"] for g in G) != B["buts"]:
            bl.append(f"gardiens : {sum(g['buts'] for g in G)} buts encaissés, {adv} {B['buts']} buts")
        for g in G:
            if g["arrets"] + g["buts"] != g["subis"]:
                bl.append(f"{g['nom']} : arrêts + buts ≠ tirs subis")
    # buteurs, minutes et passeurs contre le fichier buts
    for nom, liste in ((club, d.get("buts_club") or []), (adv, d.get("buts_adv") or [])):
        fb = [b for b in buts_match if b["club"] == nom]
        if sorted(_minute(x["minute"]) for x in liste) != sorted(int(b["minute"]) for b in fb):
            bl.append(f"{nom} : minutes des buts {[x['minute'] for x in liste]}, fichier buts {[b['minute'] for b in fb]}")
            continue
        for x in liste:
            cand = [b for b in fb if int(b["minute"]) == _minute(x["minute"])]
            if not any(b["csc"] or _meme_joueur(x["joueur"], b["joueur"]) for b in cand):
                bl.append(f"{nom} {x['minute']} : buteur {x['joueur']}, fichier buts {', '.join(b['joueur'] for b in cand)}")
            elif x.get("passeur") and not any(_meme_joueur(x["passeur"], b["passeur"] or "") for b in cand):
                bl.append(f"{nom} {x['minute']} : passeur {x['passeur']}, fichier passes {', '.join(str(b['passeur']) for b in cand)}")
    # possession
    p = d.get("possession")
    if p:
        if abs(p["A"]["pct"] + p["B"]["pct"] - 100) > 1:
            bl.append(f"possession {p['A']['pct']} % + {p['B']['pct']} % ≠ 100 %")
        for k in ("pct_mt1", "pct_mt2"):
            if abs(p["A"][k] + p["B"][k] - 100) > 1:
                bl.append(f"possession {k} : {p['A'][k]} % + {p['B'][k]} % ≠ 100 %")
        if p["A"]["sec"] + p["B"]["sec"] > 2400 + 1:
            bl.append("temps avec le ballon des deux équipes supérieur à 40:00")
        if p["A"]["n"] != A["possessions"] or p["B"]["n"] != B["possessions"]:
            bl.append(f"possessions {p['A']['n']}/{p['B']['n']} ≠ total par type {A['possessions']}/{B['possessions']}")
    # temps de jeu
    tj = d.get("temps_jeu")
    if tj:
        bl += [f"temps de jeu : {x}" for x in controles.controle_temps_jeu(tj)]
    return bl, al


def lister(base) -> tuple[dict, list]:
    """({(journee, dom): {data, pdf, k}}, anomalies). k = 0 si le club du rapport joue à domicile."""
    out, an = {}, []
    A = lambda niv, msg: an.append(controles.Anomalie(niv, "rapport club", msg))
    if not DOSSIER.is_dir():
        return out, an
    clubs = set(base.clubs.club_court)
    for f in sorted(DOSSIER.glob("*.json")):
        m = MOTIF.match(f.name)
        if not m:
            A(controles.ALERTE, f"{f.name} : nom non reconnu, attendu J09_DOMICILE-EXTERIEUR_club.json. Non publié.")
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception as err:
            A(controles.BLOQUANT, f"{f.name} : illisible ({err}). Non publié.")
            continue
        j = int(m.group(1))
        c, a = rapports._club(str(d.get("club")), clubs), rapports._club(str(d.get("adv")), clubs)
        mm = base.matchs[(base.matchs.journee == j) & (((base.matchs.dom == c) & (base.matchs.ext == a)) | ((base.matchs.dom == a) & (base.matchs.ext == c)))]
        if not c or not a or mm.empty:
            A(controles.BLOQUANT, f"{f.name} : aucun match {d.get('club')}-{d.get('adv')} en J{j} dans le fichier buts. Non publié.")
            continue
        r = mm.iloc[0]
        k = 0 if r.dom == c else 1
        score = (int(r.bd), int(r.be)) if k == 0 else (int(r.be), int(r.bd))
        b = base.buts[(base.buts.journee == j) & (base.buts.club_dom == r.dom)]
        buts = [dict(club=d["club"] if x.club_marque == c else d["adv"], minute=int(x.minute), joueur=str(x.joueur),
                     passeur=x.passeur_brut if isinstance(x.passeur_brut, str) and x.passeur_brut.strip().lower() != "x" else None,
                     csc=bool(x.est_csc)) for x in b.itertuples()]
        bl, al = controler(d, buts, score)
        for x in al:
            A(controles.ALERTE, f"{f.name} : {x}.")
        if bl:
            A(controles.BLOQUANT, f"{f.name} : {' ; '.join(bl)}. Rapport club non publié tant que ce n'est pas corrigé.")
            continue
        pdf = f.with_suffix(".pdf")
        if not pdf.exists():
            A(controles.ALERTE, f"{f.name} : PDF {pdf.name} absent, seules les données sont publiées.")
        out[(j, r.dom)] = dict(data=d, pdf=str(pdf) if pdf.exists() else None, k=k, club=c, adv=a)
    return out, an


def empreinte() -> tuple:
    return tuple((p.name, p.stat().st_mtime) for p in sorted(DOSSIER.glob("*"))) if DOSSIER.is_dir() else ()


# ------------------------------------------------------------------ affichage (mobile et ordinateur)
def _mmss(s) -> str:
    s = int(float(s or 0))       # tronqué, comme dans le rapport (pas d'arrondi)
    return f"{s // 60:02d}:{s % 60:02d}"


def _grille(entetes, lignes, largeurs, nom_w="minmax(0,1fr)", min_w=None):
    from theme import INK, MUTED, LINE, COND
    from components import e
    tpl = f"grid-template-columns: {nom_w} " + " ".join(f"{w}px" for w in largeurs)
    h = ""
    if min_w:      # tableau large : défilement horizontal sur téléphone, le nom reste lisible
        h += f'<div style="overflow-x: auto"><div style="min-width: {min_w}px">'
    h += (f'<div style="display: grid; {tpl}; gap: 4px; padding: 6px 0; border-bottom: 2px solid {INK}; font-family: {COND}; font-weight: 700; '
         f'font-size: 11px; letter-spacing: 0.04em; color: {MUTED}; text-transform: uppercase">'
         + "".join(f'<span style="text-align: {"left" if i == 0 else "center"}">{e(x)}</span>' for i, x in enumerate(entetes)) + "</div>")
    for cells in lignes:
        h += (f'<div style="display: grid; {tpl}; gap: 4px; align-items: center; padding: 8px 0; border-bottom: 1px solid {LINE}">'
              + "".join(f'<span style="{"font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis" if i == 0 else f"text-align: center; font-family: {COND}; font-weight: 700"}">{c}</span>'
                        for i, c in enumerate(cells)) + "</div>")
    return h + ("</div></div>" if min_w else "")


def sections(entree: dict, noms: dict) -> list[str]:
    """Blocs HTML de l'onglet Rapport club (mêmes chiffres que le PDF envoyé au club)."""
    import components as ui
    from components import e
    from theme import MUTED, SERIF
    d = entree["data"]
    A, B = d["A"], d["B"]
    nc, na = noms.get(entree["club"], d["club"]), noms.get(entree["adv"], d["adv"])
    p = d.get("possession")
    out = []
    pct = lambda g, t: f"{round(100 * g / t)} %" if t else "-"
    out.append(ui.section(ui.kicker(f"Rapport club, {nc}") + ui.tiles(
        ui.tile(f"{p['A']['pct']} %" if p else pct(A["duels_g"], A["duels_t"]), "possession" if p else "duels gagnés", "dark", 30),
        ui.tile(f"{A['tirs']}-{B['tirs']}", "tirs", numsize=30),
        ui.tile(f"{A['cadres']}-{B['cadres']}", "tirs cadrés", "red", 30)), pad="16px 16px 0"))
    rows = [("Tirs", A["tirs"], B["tirs"]), ("Tirs cadrés", A["cadres"], B["cadres"]), ("Tirs hors cadre", A["hc"], B["hc"]),
            ("Tirs contrés", A["contres"], B["contres"]), ("Possessions", A["possessions"], B["possessions"]),
            ("Duels gagnés", A["duels_g"], B["duels_g"]), ("Pertes de balle", A["pertes"], B["pertes"]),
            ("Récupérations", A["recup"], B["recup"]), ("Interceptions", A["inter"], B["inter"]),
            ("Passes loupées", A["passes_loupees"], B["passes_loupees"]), ("Fautes commises", A["fautes_commises"], B["fautes_commises"]),
            ("Coups francs", A["coups_francs"], B["coups_francs"]), ("Corners", A["corners"], B["corners"])]
    out.append(ui.section(ui.kicker("Face-à-face") + '<div style="height: 10px"></div>' + ui.mirror(rows, nc, na, mid_w=120)))
    if p:
        txt = (f'<div style="display: flex; justify-content: space-between; margin-top: 10px; font-size: 13px; color: {MUTED}">'
               f'<span>{_mmss(p["A"]["sec"]).replace(":", " min ")} avec le ballon, {p["A"]["n"]} possessions</span>'
               f'<span style="text-align: right">{_mmss(p["B"]["sec"]).replace(":", " min ")}, {p["B"]["n"]} possessions</span></div>')
        out.append(ui.section(ui.kicker("Temps avec le ballon") + '<div style="height: 10px"></div>'
                              + ui.mirror([("Match (%)", p["A"]["pct"], p["B"]["pct"]), ("1re mi-temps (%)", p["A"]["pct_mt1"], p["B"]["pct_mt1"]),
                                           ("2e mi-temps (%)", p["A"]["pct_mt2"], p["B"]["pct_mt2"])], nc, na, mid_w=120) + txt))
    types = [("Attaque placée 1-2-1", "att_121"), ("Attaque placée 4-0", "att_40"), ("Attaque placée (autre)", "att_autre"),
             ("Transition offensive", "trans"), ("Touche offensive", "touche_off"), ("Touche défensive", "touche_def"),
             ("Corner", "corners"), ("Coup franc", "coups_francs")]
    out.append(ui.section(ui.kicker("Possessions par type") + '<div style="height: 10px"></div>'
                          + ui.mirror([(lab, A[k], B[k]) for lab, k in types], nc, na, mid_w=150)))
    tj = d.get("temps_jeu")
    if tj:
        lig = [(f'<span style="color: {MUTED}; display: inline-block; min-width: 24px">{e(p_["numero"])}</span>{e(p_["nom"])}'
                + (" (GB)" if p_["gardien"] else ""), _mmss(p_["mt1"]), _mmss(p_["mt2"]), f"<b>{_mmss(p_['total'])}</b>")
               for p_ in sorted(tj["joueurs"], key=lambda x: -x["total"])]
        src = f'<div style="margin-top: 8px; font-size: 11px; color: {MUTED}">Temps de jeu effectif, source {e(tj.get("source") or "")}'
        src += f', {e(tj["precision"])}' if tj.get("precision") else ""
        out.append(ui.section(ui.kicker("Temps de jeu") + '<div style="height: 8px"></div>'
                              + _grille(["Joueur", "1re MT", "2e MT", "Total"], lig, [56, 56, 60]) + src + "</div>"))
    fr = lambda t: f"{t[0]}/{t[1]}"
    lig = [(e(j["nom"]), j["buts"], j["tirs"], j["cadres"], j["pertes"], j["pl"], j["recup"], j["inter"], fr(j["doff"]), fr(j["ddef"]), f'{j["fs"]}/{j["fc"]}')
           for j in d["joueurs"]]
    out.append(ui.section(ui.kicker("Les joueurs") + '<div style="height: 8px"></div>'
                          + _grille(["Joueur", "B", "Tirs", "Cad.", "Pert.", "P.L.", "Réc.", "Int.", "D.off", "D.déf", "F s/c"], lig,
                                    [22, 30, 30, 32, 32, 30, 30, 38, 38, 34], nom_w="120px", min_w=520)
                          + f'<div style="margin-top: 8px; font-size: 11px; color: {MUTED}">Cadrés : buts compris. Pertes : pertes de balle, ballons rendus et ballons récupérés par l’adversaire. P.L. : passes loupées et interceptées. Duels : gagnés / joués. F : fautes subies / commises.</div>'))
    for g in d["gardiens"]:
        out.append(ui.section(ui.kicker(f"Gardien, {g['nom']}") + ui.tiles(
            ui.tile(f"{g['arrets']}/{g['subis']}", "arrêts", "dark", 28), ui.tile(f"{g['pct']} %", "d’arrêts", numsize=28),
            ui.tile(f"{g['rel_ok']}/{g['rel_tot']}", "relances réussies", numsize=28))
            + f'<div style="margin-top: 8px; font-size: 13px">Hors cage : ' + ", ".join(
                f"<b>{n}</b> {lib if n <= 1 else plur}" for n, lib, plur in (
                    (g["inter"], "interception", "interceptions"), (g["recup"], "récupération", "récupérations"),
                    (g["pertes"], "perte de balle", "pertes de balle"), (g["pl_jeu"], "passe loupée dans le jeu", "passes loupées dans le jeu")))
            + ".</div>"))
    return out
