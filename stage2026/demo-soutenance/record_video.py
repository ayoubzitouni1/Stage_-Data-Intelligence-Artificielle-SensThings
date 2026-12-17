"""Enregistre la vidéo de démonstration T3-Shield (~2 min) en pilotant un vrai
navigateur (Playwright) sur les services réels, déjà démarrés :
  - Tableau de bord de production : http://127.0.0.1:8000
  - Serveur de démonstration       : http://127.0.0.1:8100

Ne modifie AUCUN comportement de l'application : uniquement des clics/saisies
réels sur l'interface existante, plus des sous-titres injectés dans la page
(overlay HTML/CSS local, jamais envoyé au serveur) pour remplacer la narration
orale.

Sortie : demo-soutenance/output/t3shield_demo.webm (+ conversion .mp4 séparée)
"""

import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
OUTDIR = ROOT / "output"
OUTDIR.mkdir(exist_ok=True)

DASHBOARD_URL = "http://127.0.0.1:8000/"
DEMO_URL = "http://127.0.0.1:8100/"
SUP_PASSWORD = "T3Shield2026!"

CAPTION_JS = r"""
(text) => {
  let bar = document.getElementById('__caption_bar');
  if (!bar) {
    bar = document.createElement('div');
    bar.id = '__caption_bar';
    bar.style.position = 'fixed';
    bar.style.left = '0';
    bar.style.right = '0';
    bar.style.bottom = '0';
    bar.style.zIndex = '999999';
    bar.style.background = 'linear-gradient(180deg, rgba(14,27,42,0) 0%, rgba(14,27,42,.92) 28%, rgba(14,27,42,.96) 100%)';
    bar.style.color = '#ffffff';
    bar.style.font = '600 30px/1.4 "Segoe UI", Calibri, Arial, sans-serif';
    bar.style.textAlign = 'center';
    bar.style.padding = '46px 80px 30px 80px';
    bar.style.textShadow = '0 2px 10px rgba(0,0,0,.6)';
    bar.style.pointerEvents = 'none';
    document.body.appendChild(bar);
  }
  bar.textContent = text;
}
"""

BADGE_JS = r"""
(text) => {
  let b = document.getElementById('__scene_badge');
  if (!b) {
    b = document.createElement('div');
    b.id = '__scene_badge';
    b.style.position = 'fixed';
    b.style.top = '22px';
    b.style.left = '28px';
    b.style.zIndex = '999999';
    b.style.background = '#1C7293';
    b.style.color = '#fff';
    b.style.font = '700 20px "Segoe UI", Calibri, Arial, sans-serif';
    b.style.padding = '8px 18px';
    b.style.borderRadius = '999px';
    b.style.letterSpacing = '.5px';
    b.style.boxShadow = '0 4px 14px rgba(0,0,0,.35)';
    b.style.pointerEvents = 'none';
    document.body.appendChild(b);
  }
  b.textContent = text;
}
"""

HIGHLIGHT_JS = r"""
(sel) => {
  document.querySelectorAll('.__hl').forEach(e => {
    e.classList.remove('__hl');
    e.style.outline = '';
    e.style.boxShadow = '';
  });
  const el = document.querySelector(sel);
  if (el) {
    el.classList.add('__hl');
    el.style.outline = '3px solid #FFC107';
    el.style.boxShadow = '0 0 0 6px rgba(255,193,7,.25)';
    el.style.borderRadius = '8px';
    el.scrollIntoView({block: 'center', behavior: 'instant'});
  }
}
"""


def set_caption(page, text: str) -> None:
    page.evaluate(CAPTION_JS, text)


def set_badge(page, text: str) -> None:
    page.evaluate(BADGE_JS, text)


def highlight(page, selector: str) -> None:
    page.evaluate(HIGHLIGHT_JS, selector)


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1920, "height": 1080},
            record_video_dir=str(OUTDIR),
            record_video_size={"width": 1920, "height": 1080},
        )
        page = context.new_page()

        # ── Scène 1 : intro (8 s) ────────────────────────────────────────
        page.goto((ASSETS / "intro.html").as_uri())
        page.wait_for_timeout(8000)

        # ── Scènes 2-3 : tableau de bord de production (30 s) ────────────
        page.goto(DASHBOARD_URL)
        page.wait_for_selector("#login-form", timeout=10000)
        page.fill("#f-pass", SUP_PASSWORD)
        page.click("#login-form button[type=submit]")
        page.wait_for_selector("#app-view", state="visible", timeout=10000)
        page.wait_for_timeout(800)

        set_badge(page, "VUE GLOBALE DU SYSTÈME")
        set_caption(
            page,
            "Le tableau de bord d'un superviseur régional : analyses, état du parc, risque maximal.",
        )
        highlight(page, ".kpis")
        page.wait_for_timeout(15000)

        set_badge(page, "DONNÉES IoT")
        set_caption(
            page,
            "Chaque dispositif remonte en continu sa télémétrie : batterie, température, statut des capteurs.",
        )
        highlight(page, "table")
        page.wait_for_timeout(15000)

        # ── Scène 4 : détection d'une anomalie (25 s) ────────────────────
        page.goto(DEMO_URL)
        page.wait_for_selector("#scenarios button", timeout=15000)
        page.wait_for_timeout(600)

        set_badge(page, "DÉTECTION D'UNE ANOMALIE")
        set_caption(
            page,
            "Un appareil entre dans une zone interdite : détection instantanée, alerte critique.",
        )
        page.locator("#scenarios button", has_text="Entrée en zone interdite").first.click()
        page.wait_for_timeout(1800)

        set_caption(
            page,
            "Un second appareil accélère au-delà de son comportement habituel.",
        )
        page.locator("#scenarios button", has_text="Comportement inhabituel").first.click()
        page.wait_for_timeout(4200)

        highlight(page, "#map")
        page.wait_for_timeout(18000)

        # ── Scène 5 : analyse comportementale (20 s) ──────────────────────
        set_badge(page, "ANALYSE COMPORTEMENTALE")
        set_caption(
            page,
            "Le système garde l'historique de chaque appareil pour distinguer un incident isolé d'un vrai comportement anormal.",
        )
        page.select_option("#tlDevice", value="SIM-FORBID")
        page.wait_for_timeout(700)
        highlight(page, "#timeline")
        page.wait_for_timeout(19300)

        # ── Scène 6 : Risk Score (15 s) ────────────────────────────────────
        set_badge(page, "RISK SCORE")
        set_caption(
            page,
            "Score de risque 0 à 100 : règles, apprentissage automatique et écart au comportement habituel, combinés.",
        )
        highlight(page, "#risks")
        page.wait_for_timeout(15000)

        # ── Scène 7 : explicabilité (15 s) ─────────────────────────────────
        set_badge(page, "EXPLICABILITÉ")
        set_caption(
            page,
            "Chaque alerte s'explique : la vitesse mesurée, la baseline habituelle de l'appareil, l'écart statistique.",
        )
        page.locator(".card", has_text="Comportement inhabituel").first.click()
        page.wait_for_timeout(700)
        highlight(page, ".card.open")
        page.wait_for_timeout(14300)

        # ── Scène 8 : conclusion (7 s) ──────────────────────────────────────
        page.goto((ASSETS / "outro.html").as_uri())
        page.wait_for_timeout(7000)

        context.close()
        browser.close()

        # Récupère le fichier vidéo produit par Playwright (nom aléatoire)
        vids = sorted(OUTDIR.glob("*.webm"), key=lambda f: f.stat().st_mtime)
        if not vids:
            print("ERREUR: aucune vidéo produite", file=sys.stderr)
            sys.exit(1)
        final = vids[-1]
        target = OUTDIR / "t3shield_demo.webm"
        final.replace(target)
        print(f"OK: {target}")


if __name__ == "__main__":
    main()
