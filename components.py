"""
Briques visuelles de l'appli (HTML/SVG en Python).
Chaque fonction renvoie une chaîne HTML ; les pages les assemblent puis appellent ui.show().
Les liens internes sont des URL à paramètres (?page=...) : chaque fiche a donc une adresse partageable.
"""
from __future__ import annotations
import base64
import re
import unicodedata
import html as _html
from pathlib import Path
from urllib.parse import quote

import streamlit as st

import config as C
from theme import CR, PAPER, INK, RED, MUTED, LINE, SOFT, SERIF, SANS, COND

e = _html.escape


def svg_img(svg: str, w=None, h=None, alt="") -> str:
    """st.html nettoie les balises <svg> : on les passe en image data-URI."""
    if 'xmlns=' not in svg:
        svg = svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    src = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    size = (f'width="{w}" ' if w else "") + (f'height="{h}" ' if h else "")
    style = "display: block; max-width: 100%;" + ("" if w else " width: 100%; height: auto;")
    return f'<img src="{src}" {size}alt="{e(alt)}" style="{style}">'


def show(h: str):
    """Affiche un bloc HTML dans la page (sans iframe)."""
    st.html(h)


def score_officiel(m) -> tuple:
    """(buts dom, buts ext) affichés : score officiel si le match a été perdu par pénalité, sinon score du terrain."""
    return (m.od, m.oe) if getattr(m, "pen", "") else (m.bd, m.be)


def mention_penalite(m, noms) -> str:
    """« MATCH PERDU PAR PÉNALITÉ (ACASA) · SUR LE TERRAIN 5-0 », ou "" si match normal."""
    if not getattr(m, "pen", ""):
        return ""
    return f"MATCH PERDU PAR PÉNALITÉ ({e(noms.get(m.pen, m.pen)).upper()}) · SUR LE TERRAIN {m.bd}-{m.be}"


def ordinal(n) -> str:
    """Suffixe d'ordinal : 1er, 2e, 3e..."""
    return "er" if str(n).strip() == "1" else "e"


def rang_buteur(rang: int, nb: int, ex_aequo: bool) -> str:
    """« Meilleur buteur de D1 », « Co-meilleur buteur de D1 », « 3e buteur de D1 (ex æquo) »."""
    if not nb:
        return "Pas encore buteur"
    if rang == 1:
        return "Co-meilleur buteur de D1" if ex_aequo else "Meilleur buteur de D1"
    return f"{rang}{ordinal(rang)} buteur de D1" + (" (ex æquo)" if ex_aequo else "")


def site_court(url) -> str:
    """https://www.exemple.fr/page/?x=1 -> exemple.fr/page (lisible dans une fiche)."""
    u = re.sub(r"^https?://(www\.)?", "", str(url).strip())
    return u.split("?")[0].rstrip("/")


def de(nom) -> str:
    """« de » ou « d’ » devant un nom (but d’Axel KIRTYS, but de Bilal FAHMI)."""
    return "d’" if str(nom)[:1].upper() in "AEIOUYÀÂÄÉÈÊËÎÏÔÖÙÛÜ" else "de "


def fr(x, d=1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


# ------------------------------------------------------------- icônes
ICON = {
    "une": '<path d="M4 5h13v14H6a2 2 0 0 1-2-2z"/><path d="M17 8h3v9a2 2 0 0 1-2 2"/><path d="M7 9h7M7 13h7M7 16h4"/>',
    "match": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5l3.2 2.3-1.2 3.8h-4l-1.2-3.8z"/>',
    "class": '<path d="M5 20V10M12 20V4M19 20v-6"/>',
    "club": '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/>',
    "joueur": '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c1-4 4-6 7-6s6 2 7 6"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "chev": '<path d="M9 6l6 6-6 6"/>',
    "edf": '<path d="M5 21V4"/><path d="M5 4.5h13l-2.5 4 2.5 4H5"/>',
}


def icon(n, s=22, c=INK, sw=1.8):
    return svg_img(f'<svg width="{s}" height="{s}" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="{sw}" '
                   f'stroke-linecap="round" stroke-linejoin="round">{ICON[n]}</svg>', s, s)


# ------------------------------------------------------------- images (logos, photos)
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def _cle_image(nom: str) -> str:
    """'Axel Kirtys Zorohuidi' ou 'ACASA' -> 'axel-kirtys-zorohuidi', 'acasa' : majuscules, accents et espaces ignorés."""
    t = unicodedata.normalize("NFKD", str(nom)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def _miniature(p: Path, cote: int) -> str:
    """Image réduite à `cote` pixels maximum (les originaux font souvent 1 Mo : la page deviendrait énorme).
    Logos en PNG (transparence gardée), photos en JPEG. Si la réduction échoue, on garde l'original."""
    try:
        from PIL import Image
        import io
        im = Image.open(p)
        im.thumbnail((cote, cote))
        buf = io.BytesIO()
        if im.mode in ("RGBA", "LA", "P"):
            im.convert("RGBA").save(buf, "PNG", optimize=True)
            mime = "image/png"
        else:
            im.convert("RGB").save(buf, "JPEG", quality=82, optimize=True)
            mime = "image/jpeg"
        return f"data:{mime};base64,{base64.b64encode(buf.getvalue()).decode()}"
    except Exception:
        return f"data:{_MIME[p.suffix.lower()]};base64,{base64.b64encode(p.read_bytes()).decode()}"


@st.cache_data(show_spinner=False)
def _images(dossier: str, empreinte: tuple, cote: int = 160) -> dict:
    """Images d'un dossier : clé tolérante -> image réduite prête à afficher. Relu seulement si le dossier change."""
    out = {}
    for p in sorted(Path(dossier).iterdir()):
        if p.is_file() and p.suffix.lower() in _MIME and _cle_image(p.stem) not in out:
            out[_cle_image(p.stem)] = _miniature(p, cote)
    return out


# Noms de fichiers saisis dans le fichier fiches (colonnes « logo » et « photo »), remplis par app_mobile.py.
# Ex. LOGOS = {"ACASA": "8.png"} : le site prend alors assets/clubs/8.png pour ACASA.
LOGOS: dict = {}
PHOTOS: dict = {}
COULEURS: dict = {}       # club -> (couleur_1, couleur_2), codes hex du fichier fiches


def _hex(v):
    v = str(v or "").strip()
    return v.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", v) else None


def _lab(h):
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    f = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = f(r), f(g), f(b)
    X, Y, Z = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505, 0.2126 * r + 0.7152 * g + 0.0722 * b, (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089
    t = lambda v: v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116
    return 116 * t(Y) - 16, 500 * (t(X) - t(Y)), 200 * (t(Y) - t(Z))


def proches(a, b) -> bool:
    """Deux couleurs qu'on confondrait à l'œil."""
    la, lb = _lab(a), _lab(b)
    return sum((x - y) ** 2 for x, y in zip(la, lb)) ** 0.5 < 25


def texte_sur(fond) -> str:
    return "#FFFFFF" if _lab(fond)[0] < 62 else INK


def couleurs_club(club):
    """(fond, bord) d'un club ; à défaut, noir et crème."""
    return COULEURS.get(club, (INK, PAPER))


def couleurs_match(dom, ext):
    """(fond, bord) du domicile et de l'extérieur. Si les deux clubs se ressemblent, l'extérieur inverse ses couleurs."""
    d = COULEURS.get(dom, (INK, PAPER))
    x = COULEURS.get(ext, (RED, PAPER))
    if proches(d[0], x[0]):
        x = (x[1], x[0])
    return d, x


def bande_club(club=None, h=6, cols=None) -> str:
    """Bande aux 2 couleurs du club (2/3 couleur 1, 1/3 couleur 2), comme la bande tricolore de la France."""
    c1, c2 = cols or couleurs_club(club)
    return (f'<div style="display: flex; height: {h}px; width: 100%; overflow: hidden; flex-shrink: 0">'
            f'<span style="flex: 2; background: {c1}"></span><span style="flex: 1; background: {c2}; box-shadow: inset 0 0 0 0.5px {LINE}"></span></div>')


def pastille_club(cols, size=12) -> str:
    """Petit rond aux couleurs d'une équipe (légendes) : fond couleur 1, anneau couleur 2."""
    c1, c2 = cols
    bord = c2 if not proches(c2, PAPER) else LINE
    return (f'<span style="display: inline-block; width: {size}px; height: {size}px; border-radius: 50%; background: {c1}; '
            f'box-shadow: 0 0 0 2px {bord}; flex-shrink: 0"></span>')


def declarer_images(clubs, joueurs) -> None:
    """Retient, pour chaque club et chaque joueur, le nom de fichier écrit dans le fichier fiches."""
    def lire(df, cle, col):
        if col not in df:
            return {}
        return {k: str(v).strip() for k, v in zip(df[cle], df[col]) if isinstance(v, str) and v.strip()}
    LOGOS.clear(); LOGOS.update(lire(clubs, "club_court", "logo"))
    COULEURS.clear()
    if "couleur_1" in clubs:
        for c, a1, a2 in zip(clubs.club_court, clubs.couleur_1, clubs.get("couleur_2", clubs.couleur_1)):
            if _hex(a1):
                COULEURS[c] = (_hex(a1), _hex(a2) or PAPER)
    PHOTOS.clear(); PHOTOS.update(lire(joueurs, "id_joueur", "photo"))


def _sans_extension(nom: str) -> str:
    p = Path(str(nom))
    return p.stem if p.suffix.lower() in _MIME else str(nom)


def _image(sous_dossier: str, nom: str, saisi: str | None = None) -> str | None:
    """Image de assets/<sous_dossier>. On cherche d'abord le nom écrit dans le fichier fiches (ex. 8.png),
    puis le nom du club ou du joueur (ACASA.png, acasa.PNG, Axel Kirtys Zorohuidi.JPG...)."""
    d = C.ASSETS_DIR / sous_dossier
    if not d.is_dir():
        return None
    empreinte = tuple(sorted((p.name, p.stat().st_mtime, p.stat().st_size) for p in d.iterdir() if p.is_file()))
    dispo = _images(str(d), empreinte, 160 if sous_dossier == "clubs" else 320)
    if saisi and _cle_image(_sans_extension(saisi)) in dispo:
        return dispo[_cle_image(_sans_extension(saisi))]
    return dispo.get(_cle_image(nom))


# ------------------------------------------------------------- liens vers les fiches
# Logo ou nom de club, nom de joueur : cliquables partout. Lien HTML normal (adresse partageable, clic molette = nouvel onglet) ;
# SCRIPT_LIENS le transforme en changement de page Streamlit, sans rechargement. Sans le script, le lien marche quand même (rechargement).
CLUBS_LIENS: set = set()       # clubs qui ont une fiche, rempli par app_mobile.py
JOUEURS_LIENS: set = set()     # id des joueurs qui ont une fiche, rempli par app_mobile.py

SCRIPT_LIENS = """<script>
/* Clic sur un lien de fiche : on demande à Streamlit de changer de page avec les bons paramètres,
   comme ses propres liens (pas de rechargement). En cas d'échec, le lien normal prend le relais. */
if (!window.__liensD1) { window.__liensD1 = 1;
  var appD1 = function () {
    if (window.__appD1) return window.__appD1;
    var el = document.querySelector('[data-testid="stApp"]'); if (!el) return null;
    var k = Object.keys(el).find(function (x) { return x.indexOf("__reactFiber$") === 0; }); var f = k && el[k];
    while (f) { var s = f.stateNode; if (s && typeof s.onPageChange === "function" && s.appNavigation) return (window.__appD1 = s); f = f.return; }
    return null;
  };
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest && ev.target.closest("a[data-nav]");
    if (!a || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    try {
      var u = new URL(a.href), A = appD1(), pg = A && A.appNavigation.findPageByUrlPath(u.pathname);
      if (!pg) return;
      ev.preventDefault(); ev.stopPropagation();
      A.onPageChange(pg.pageScriptHash, u.search.replace(/^\\?/, ""));
    } catch (err) { window.location.href = a.href; }
  }, true);
  /* Bouton retour / avance du navigateur : Streamlit renvoie sinon les paramètres de la page quittée
     (ex. retour sur /club avec l'id d'un joueur). On lui passe ceux de l'adresse. */
  window.addEventListener("popstate", function (ev) {
    try {
      if (document.location.hash) return;
      var A = appD1(), pg = A && A.appNavigation.findPageByUrlPath(document.location.pathname);
      if (!pg) return;
      ev.stopImmediatePropagation();
      A.onPageChange(pg.pageScriptHash, document.location.search.replace(/^\\?/, ""), true);
    } catch (err) {}
  }, true);
}
</script>"""

CSS_LIENS = """<style>
a.d1l { color: inherit !important; text-decoration: none !important; position: relative; z-index: 4; cursor: pointer; }
a.d1l:hover .d1n, a.d1l.d1n:hover { text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: 2px; }
a.d1l.d1b { display: inline-flex; flex-shrink: 0; }
.stElementContainer:has(> .stHtml script) { display: none; }
</style>"""


def _lien(cible, val, inner, bloc=False):
    cls = "d1l d1b" if bloc else "d1l d1n"
    return f'<a class="{cls}" data-nav href="{cible}?id={quote(str(val))}">{inner}</a>'


def lien_club(club, inner, bloc=False) -> str:
    """inner (HTML déjà échappé) cliquable vers la fiche du club, si elle existe."""
    return _lien("club", club, inner, bloc) if club in CLUBS_LIENS else inner


def lien_joueur(id_joueur, inner, bloc=False) -> str:
    """inner (HTML déjà échappé) cliquable vers la fiche du joueur, si elle existe."""
    return _lien("joueur", id_joueur, inner, bloc) if isinstance(id_joueur, str) and id_joueur in JOUEURS_LIENS else inner


def logo_or_badge(club: str, size=28, fs=10, dark=True, lien=True) -> str:
    """Logo du club (cliquable vers sa fiche), sinon pastille avec l'abréviation."""
    h = _logo_brut(club, size, fs, dark)
    return lien_club(club, h, bloc=True) if lien else h


def _logo_brut(club: str, size=28, fs=10, dark=True) -> str:
    src = _image("clubs", club, LOGOS.get(club))
    if src:
        return f'<img src="{src}" alt="" width="{size}" height="{size}" style="width: {size}px; height: {size}px; object-fit: contain; flex-shrink: 0">'
    bg, fg = (INK, "#fff") if dark else (PAPER, INK)
    return (f'<span style="display: inline-flex; align-items: center; justify-content: center; width: {size}px; height: {size}px; '
            f'flex-shrink: 0; border-radius: 50%; background: {bg}; color: {fg}; border: 1.5px solid {INK}; font-family: {COND}; '
            f'font-weight: 700; font-size: {fs}px">{C.ABREV_CLUBS.get(club, club[:3])}</span>')


def photo(id_joueur: str, w=96, h=116) -> str:
    src = _image("joueurs", id_joueur, PHOTOS.get(id_joueur))
    if src:
        return f'<img src="{src}" alt="" style="width: {w}px; height: {h}px; object-fit: cover; border-radius: 10px; flex-shrink: 0">'
    return (f'<div style="width: {w}px; height: {h}px; flex-shrink: 0; border-radius: 10px; background: {SOFT}; display: flex; '
            f'align-items: flex-end; justify-content: center; overflow: hidden">'
            + svg_img(f'<svg width="{w*0.8:.0f}" height="{h*0.8:.0f}" viewBox="0 0 24 24" fill="{LINE}">'
                      f'<circle cx="12" cy="8" r="4.5"/><path d="M2 24c1-6 5-9 10-9s9 3 10 9z"/></svg>', int(w*0.8), int(h*0.8)) + '</div>')


def photo_rond(id_joueur, d=56, bord="#fff") -> str:
    """Photo du joueur dans un rond (cadrée sur le visage), ou silhouette s'il n'y a pas encore de photo."""
    src = _image("joueurs", id_joueur, PHOTOS.get(id_joueur)) if id_joueur else None
    cadre = f"width: {d}px; height: {d}px; border-radius: 50%; border: 3px solid {bord}; box-sizing: border-box; flex-shrink: 0"
    if src:
        return f'<img src="{src}" alt="" style="{cadre}; object-fit: cover; object-position: 50% 15%; background: {CR}">'
    return (f'<div style="{cadre}; background: {CR}; overflow: hidden; display: flex; align-items: flex-end; justify-content: center">'
            + svg_img(f'<svg width="{d*0.78:.0f}" height="{d*0.78:.0f}" viewBox="0 0 24 24" fill="{LINE}">'
                      f'<circle cx="12" cy="8" r="4.5"/><path d="M2 24c1-6 5-9 10-9s9 3 10 9z"/></svg>', int(d*0.78), int(d*0.78)) + '</div>')


# ------------------------------------------------------------- blocs texte
def kicker(txt, mt=0, color=RED):
    return (f'<div style="margin-top: {mt}px; display: flex; flex-direction: column; gap: 6px">'
            f'<div style="font-family: {COND}; font-weight: 700; font-size: 12px; letter-spacing: 0.14em; text-transform: uppercase; color: {color}">{e(txt)}</div>'
            f'<div style="height: 2px; background: {INK}"></div></div>')


def section(inner, pad="22px 16px 0"):
    return f'<section style="padding: {pad}">{inner}</section>'


def tile(num, label, style="paper", numsize=34):
    bg, fg, lc, bd = {
        "paper": (PAPER, INK, MUTED, f"1.5px solid {INK}"),
        "dark": (INK, "#fff", "#E9E2D5", "none"),
        "red": (RED, "#fff", "#fff", "none"),
    }[style]
    return (f'<div style="flex: 1; min-width: 0; background: {bg}; color: {fg}; border: {bd}; border-radius: 10px; padding: 12px 12px 10px; '
            f'display: flex; flex-direction: column; gap: 4px"><div style="font-family: {SERIF}; font-size: {numsize}px; line-height: 1">{num}</div>'
            f'<div style="font-family: {COND}; font-weight: 600; font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: {lc}">{label}</div></div>')


def tiles(*t, mt=12):
    return f'<div style="display: flex; gap: 8px; margin-top: {mt}px">{"".join(t)}</div>'


# victoire, nul, défaite : mêmes couleurs que les dossiers et les bilans
VERT, ORANGE, ROUGE_D = "#2E8B57", "#E07B00", "#D23F3F"


def form_chip(r, s=20):
    base = (f"display: inline-flex; width: {s}px; height: {s}px; align-items: center; justify-content: center; "
            f"font-family: {COND}; font-weight: 700; font-size: 11px; border-radius: 3px; box-sizing: border-box")
    if r == "V":
        return f'<span title="Victoire" style="{base}; background: {VERT}; color: #fff">V</span>'
    if r == "D":
        return f'<span title="Défaite" style="{base}; background: {ROUGE_D}; color: #fff">D</span>'
    return f'<span title="Nul" style="{base}; background: {ORANGE}; color: #fff">N</span>'


def empty(msg):
    return (f'<div style="margin-top: 12px; padding: 14px; border: 1.5px dashed {LINE}; border-radius: 10px; '
            f'font-size: 13px; color: {MUTED}">{msg}</div>')


# ------------------------------------------------------------- navigation (contenu des zones cliquables, voir nav.py)
def titre_bar(title, sub=None):
    s = (f'<div style="font-family: {COND}; font-weight: 600; font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase; '
         f'color: {RED}; margin-top: 4px">{e(sub)}</div>') if sub else ""
    return f'<div style="min-width: 0"><div style="font-family: {SERIF}; font-size: 26px; line-height: 1.05">{e(title)}</div>{s}</div>'


def back_btn():
    return f'<div style="display: flex; width: 40px; height: 44px; align-items: center; margin-left: -8px">{icon("back", 24)}</div>'


def fleche(sens, actif, taille=40):
    """Bouton rond précédent (-1) / suivant (+1), grisé s'il n'y a nulle part où aller."""
    return (f'<div title="{"Page précédente" if sens < 0 else "Page suivante"}" style="display: flex; width: {taille}px; height: {taille}px; '
            f'align-items: center; justify-content: center; border-radius: 999px; border: 1.5px solid {INK if actif else LINE}; '
            f'background: {PAPER}; opacity: {1 if actif else 0.45}; box-sizing: border-box">'
            f'{icon("back" if sens < 0 else "chev", int(taille * 0.5), INK if actif else MUTED, 2.2)}</div>')


def tab_item(lab, on):
    st_ = (f"border-bottom: 3px solid {RED}; color: {INK}; font-weight: 700" if on
           else f"border-bottom: 3px solid transparent; color: {MUTED}; font-weight: 600")
    return (f'<div style="{st_}; padding: 13px 2px 9px; font-family: {COND}; font-size: 14px; letter-spacing: 0.05em; '
            f'text-transform: uppercase; white-space: nowrap">{e(lab)}</div>')


def pill_item(lab, on):
    s = (f"background: {INK}; color: #fff; border: 1.5px solid {INK}" if on else f"background: {PAPER}; color: {INK}; border: 1.5px solid {INK}")
    return (f'<div style="{s}; border-radius: 999px; min-width: 48px; height: 36px; padding: 0 14px; box-sizing: border-box; display: flex; '
            f'align-items: center; justify-content: center; font-family: {COND}; font-weight: 700; font-size: 14px; white-space: nowrap">{e(lab)}</div>')


def seg_item(lab, on):
    return (f'<div style="height: 40px; display: flex; align-items: center; justify-content: center; border-radius: 8px; '
            f'background: {INK if on else "transparent"}; color: {"#fff" if on else INK}; font-family: {COND}; font-weight: 700; font-size: 13px">{e(lab)}</div>')


# Bande bleu-blanc-rouge : signe distinctif de l'Équipe de France partout sur le site (menu, encarts).
BLEU_FR = "#1F3A93"


def bande_fr(h=4, w="100%") -> str:
    return (f'<div style="display: flex; width: {w}; height: {h}px; border-radius: 2px; overflow: hidden; flex-shrink: 0">'
            f'<span style="flex: 1; background: {BLEU_FR}"></span><span style="flex: 1; background: #fff; box-shadow: inset 0 0 0 0.5px {LINE}"></span>'
            f'<span style="flex: 1; background: {RED}"></span></div>')


def nav_item(k, lab, on):
    c = RED if on else INK
    if k == "edf":            # Équipe de France mise en valeur : bleu, bande tricolore
        c = RED if on else BLEU_FR
        return (f'<div style="display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; height: 54px; '
                f'color: {c}; font-family: {COND}; font-weight: 800; font-size: 10px; letter-spacing: 0.01em; white-space: nowrap; '
                f'text-transform: uppercase; border-bottom: 3px solid {RED if on else "transparent"}; box-sizing: border-box">'
                f'{bande_fr(3, "22px")}{icon(k, 18, c)}<span>{lab}</span></div>')
    return (f'<div style="display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; height: 54px; '
            f'color: {c}; font-family: {COND}; font-weight: {700 if on else 600}; font-size: 10px; letter-spacing: 0.01em; white-space: nowrap; '
            f'text-transform: uppercase; border-bottom: 3px solid {RED if on else "transparent"}; box-sizing: border-box">{icon(k, 20, c)}<span>{lab}</span></div>')


def footer():
    return (f'<div style="padding: 28px 16px 8px; font-size: 11px; color: {MUTED}; line-height: 1.5">'
            f'Base partie des feuilles de match officielles FFF, vérifiée à la vidéo par Victor Geoffroy. Site non officiel. Crédits : clubs, joueurs, FFF.</div>')


# ------------------------------------------------------------- lignes de listes
BADGE_ANALYSE = (f'<span title="Match analysé : rapport disponible" style="display: inline-block; background: {RED}; color: #fff; border-radius: 3px; '
                 f'padding: 2px 5px; font-family: {COND}; font-weight: 700; font-size: 9px; letter-spacing: 0.06em">ANALYSÉ</span>')


def match_row(m, noms, analyse=False):
    pen = getattr(m, "pen", "")
    bd, be = (m.od, m.oe) if pen else (m.bd, m.be)       # score officiel (match perdu par pénalité)
    wd, we = bd > be, be > bd

    def side(club, s, win):
        return (f'<div style="display: flex; align-items: center; gap: 10px">{logo_or_badge(club, 26, 9)}'
                f'<span style="flex: 1; font-weight: {700 if win else 500}; font-size: 15px">{lien_club(club, e(noms[club]))}</span>'
                f'<span style="font-family: {SERIF}; font-size: 20px; line-height: 1; color: {INK if win or not (wd or we) else MUTED}">{s}</span></div>')
    return (f'<div style="display: flex; align-items: center; gap: 12px; padding: 12px 16px; '
            f'border-bottom: 1px solid {LINE}; background: {PAPER}"><div style="width: 58px; display: flex; flex-direction: column; align-items: flex-start; gap: 5px; font-family: {COND}; font-weight: 700; '
            f'font-size: 11px; color: {MUTED}">FIN<span style="font-weight: 500">{"PÉNALITÉ" if pen else f"MT {m.mt_d}-{m.mt_e}"}</span>{BADGE_ANALYSE if analyse else ""}</div><div style="flex: 1; display: flex; flex-direction: column; gap: 8px">'
            f'{side(m.dom, bd, wd)}{side(m.ext, be, we)}</div>{icon("chev", 18, MUTED)}</div>')


def rank_row(rang, titre, sous, valeur, highlight=False, pad="10px 16px", sous_html=None):
    """sous_html : sous-titre déjà en HTML (ex. nom de club cliquable), remplace sous."""
    return (f'<div style="display: grid; grid-template-columns: 22px minmax(0,1fr) 40px; gap: 10px; align-items: center; '
            f'padding: {pad}; border-bottom: 1px solid {LINE}; background: {PAPER}">'
            f'<span style="font-family: {COND}; font-weight: 700; color: {RED if highlight else MUTED}">{rang}</span>'
            f'<span style="min-width: 0"><span style="display: block; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis">{e(titre)}</span>'
            f'<span style="display: block; font-size: 12px; color: {MUTED}">{sous_html if sous_html is not None else e(sous)}</span></span>'
            f'<span style="font-family: {SERIF}; font-size: 20px; text-align: right">{valeur}</span></div>')


# ------------------------------------------------------------- graphiques SVG
def hbars(items, maxv, label_w=130, bh=14, fs=12):
    """items = [(libellé, valeur, couleur)]"""
    out = ""
    for lab, v, col in items:
        w = 0 if not maxv else max(2, round(100 * v / maxv))
        out += (f'<div style="display: grid; grid-template-columns: {label_w}px minmax(0,1fr); gap: 8px; align-items: center">'
                f'<div style="font-size: {fs}px">{e(lab)}</div><div style="display: flex; align-items: center; gap: 6px">'
                f'<div style="width: calc({w}% - 30px); min-width: 2px; height: {bh}px; background: {col}; border-radius: 2px"></div>'
                f'<div style="font-family: {COND}; font-weight: 700; font-size: {fs+1}px">{v}</div></div></div>')
    return f'<div style="display: flex; flex-direction: column; gap: 10px">{out}</div>'


def mirror(rows, left_label, right_label, unit=20, mid_w=112, cols=None):
    """Barres face à face : rows = [(libellé, gauche, droite)]. cols = ((fond, bord) gauche, (fond, bord) droite)."""
    (cg, bg_), (cd, bd_) = cols or ((INK, PAPER), (RED, PAPER))
    out = (f'<div style="display: flex; justify-content: space-between; font-family: {COND}; font-weight: 700; font-size: 12px; '
           f'letter-spacing: 0.06em; text-transform: uppercase"><span style="display: inline-flex; align-items: center; gap: 6px">{pastille_club((cg, bg_), 10)}{e(left_label)}</span>'
           f'<span style="display: inline-flex; align-items: center; gap: 6px">{e(right_label)}{pastille_club((cd, bd_), 10)}</span></div>')
    out += '<div style="display: flex; flex-direction: column; gap: 10px; margin-top: 8px">'
    mx = max([max(a, b) for _, a, b in rows] + [1])
    for lab, a, b in rows:
        out += (f'<div style="display: grid; grid-template-columns: 24px minmax(0,1fr) {mid_w}px minmax(0,1fr) 24px; align-items: center; gap: 6px">'
                f'<span style="font-family: {SERIF}; font-size: 16px; text-align: right">{a}</span>'
                f'<div style="display: flex; justify-content: flex-end"><div style="height: 12px; width: {100*a/mx:.0f}%; background: {cg}; box-shadow: inset 0 0 0 1.5px {bg_ if cg.upper() in ("#FFFFFF",) else cg}; border-radius: 2px"></div></div>'
                f'<span style="text-align: center; font-size: 12px">{e(lab)}</span>'
                f'<div><div style="height: 12px; width: {100*b/mx:.0f}%; background: {cd}; box-shadow: inset 0 0 0 1.5px {bd_ if cd.upper() in ("#FFFFFF",) else cd}; border-radius: 2px"></div></div>'
                f'<span style="font-family: {SERIF}; font-size: 16px">{b}</span></div>')
    return out + "</div>"


def score_progressif(buts, dom, ext, noms):
    """Courbe en escalier du score sur 40 minutes."""
    W, H, PL, PB = 358, 170, 26, 24
    mx = max(int(buts.score_dom_apres.max() or 0), int(buts.score_ext_apres.max() or 0), 2)
    xs = lambda m: PL + (W - PL - 8) * m / C.DUREE_MATCH
    ys = lambda v: 10 + (H - PB - 10) * (1 - v / mx)

    def path(club):
        d, v = f"M{xs(0):.1f},{ys(0):.1f}", 0
        for r in buts.itertuples():
            if r.club_marque == club:
                v += 1
                d += f" H{xs(r.minute):.1f} V{ys(v):.1f}"
        return d + f" H{xs(C.DUREE_MATCH):.1f}"
    step = 1 if mx <= 6 else 2
    grid = "".join(f'<line x1="{PL}" x2="{W-8}" y1="{ys(v):.1f}" y2="{ys(v):.1f}" stroke="{LINE}"/>'
                   f'<text x="{PL-6}" y="{ys(v)+4:.1f}" font-size="10" text-anchor="end" fill="{MUTED}" font-family="Archivo">{v}</text>'
                   for v in range(0, mx + 1, step))
    xt = "".join(f'<text x="{xs(m):.1f}" y="{H-6}" font-size="10" text-anchor="middle" fill="{MUTED}" font-family="Archivo">{m}\u2019</text>'
                 for m in (0, 10, 20, 30, 40))
    legend = (f'<div style="display: flex; gap: 14px; font-size: 12px; margin-bottom: 4px"><span style="display: inline-flex; align-items: center; gap: 6px">'
              f'<span style="width: 18px; height: 3px; background: {INK}"></span>{e(noms[dom])}</span><span style="display: inline-flex; align-items: center; gap: 6px">'
              f'<span style="width: 18px; height: 3px; background: {RED}"></span>{e(noms[ext])}</span></div>')
    return legend + svg_img(f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
                     f'<rect x="{xs(20):.1f}" y="10" width="1" height="{H-PB-10}" fill="{INK}"/>{grid}{xt}'
                     f'<path d="{path(dom)}" fill="none" stroke="{INK}" stroke-width="3"/>'
                     f'<path d="{path(ext)}" fill="none" stroke="{RED}" stroke-width="3"/></svg>', alt="Score minute par minute")


def frise(minutes_labels):
    """Frise 40' avec un point par but : [(minute, libellé sous le point)]."""
    W = 358
    dots = ""
    for m, lab in minutes_labels:
        x = 14 + (W - 28) * m / C.DUREE_MATCH
        dots += (f'<circle cx="{x:.1f}" cy="34" r="8" fill="{RED}" stroke="{CR}" stroke-width="2"/>'
                 f'<text x="{x:.1f}" y="60" font-size="10" text-anchor="middle" fill="{INK}" font-family="Archivo" font-weight="700">{e(lab)}</text>')
    return svg_img(f'<svg width="{W}" height="70" viewBox="0 0 {W} 70"><rect x="14" y="31" width="{W-28}" height="6" rx="3" fill="{SOFT}"/>'
            f'<line x1="{W/2}" x2="{W/2}" y1="18" y2="48" stroke="{INK}" stroke-width="1.5"/>'
            f'<text x="{W/2}" y="12" font-size="9" text-anchor="middle" fill="{MUTED}" font-family="Archivo Narrow" letter-spacing="1">MI-TEMPS</text>'
            f'<text x="14" y="12" font-size="9" fill="{MUTED}" font-family="Archivo">0\u2019</text>'
            f'<text x="{W-14}" y="12" font-size="9" text-anchor="end" fill="{MUTED}" font-family="Archivo">40\u2019</text>{dots}</svg>', alt="Minutes des buts")


def tranches_miroir(marques: dict, encaisses: dict, bulles=None):
    """bulles : texte affiché au survol / toucher de chaque ligne (CSS blocs.SURVOL_CSS à inclure dans la page)."""
    mx = max(list(marques.values()) + list(encaisses.values()) + [1])
    out = (f'<div style="display: flex; justify-content: space-between; font-family: {COND}; font-weight: 700; font-size: 11px; letter-spacing: 0.08em">'
           f'<span>MARQUÉS</span><span style="color: {RED}">ENCAISSÉS</span></div><div style="display: flex; flex-direction: column; gap: 6px; margin-top: 8px">')
    for n, k in enumerate(marques):
        a, b = marques[k], encaisses.get(k, 0)
        if bulles:
            out += f'<div class="d1-ligne" tabindex="0"><div class="d1-bulle bas">{bulles[n]}</div>'
        out += (f'<div style="display: grid; grid-template-columns: minmax(0,1fr) 52px minmax(0,1fr); align-items: center; gap: 6px">'
                f'<div style="display: flex; justify-content: flex-end; align-items: center; gap: 6px"><span style="font-family: {COND}; font-weight: 700; font-size: 12px">{a or ""}</span>'
                f'<div style="height: 14px; width: {80*a/mx:.0f}%; background: {INK}; border-radius: 2px"></div></div>'
                f'<span style="text-align: center; font-family: {COND}; font-size: 11px; color: {MUTED}">{k}\u2019</span>'
                f'<div style="display: flex; align-items: center; gap: 6px"><div style="height: 14px; width: {80*b/mx:.0f}%; background: {RED}; border-radius: 2px"></div>'
                f'<span style="font-family: {COND}; font-weight: 700; font-size: 12px">{b or ""}</span></div></div>')
        if bulles:
            out += "</div>"
    return out + "</div>"
