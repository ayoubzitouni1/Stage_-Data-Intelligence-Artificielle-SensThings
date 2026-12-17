"""Variante SANS sous-titres/bandeaux de `record_video.py` — mêmes actions
réelles, exactement le même déroulé et le même minutage, mais sans aucun
texte injecté à l'écran (ni bandeau de légende, ni badge de scène). Seul le
surlignage jaune (pas du texte) est conservé pour guider l'œil.

Les diapositives d'intro/outro (titre du projet) sont conservées : ce ne sont
pas des sous-titres de narration, mais un générique de début/fin.

Ne modifie pas `record_video.py` ni la vidéo déjà produite.
Sortie : demo-soutenance/output/t3shield_demo_no_captions.webm (+ .mp4)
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

        highlight(page, ".kpis")
        page.wait_for_timeout(15000)

        highlight(page, "table")
        page.wait_for_timeout(15000)

        # ── Scène 4 : détection d'une anomalie (25 s) ────────────────────
        page.goto(DEMO_URL)
        page.wait_for_selector("#scenarios button", timeout=15000)
        page.wait_for_timeout(600)

        page.locator("#scenarios button", has_text="Entrée en zone interdite").first.click()
        page.wait_for_timeout(1800)

        page.locator("#scenarios button", has_text="Comportement inhabituel").first.click()
        page.wait_for_timeout(4200)

        highlight(page, "#map")
        page.wait_for_timeout(18000)

        # ── Scène 5 : analyse comportementale (20 s) ──────────────────────
        page.select_option("#tlDevice", value="SIM-FORBID")
        page.wait_for_timeout(700)
        highlight(page, "#timeline")
        page.wait_for_timeout(19300)

        # ── Scène 6 : Risk Score (15 s) ────────────────────────────────────
        highlight(page, "#risks")
        page.wait_for_timeout(15000)

        # ── Scène 7 : explicabilité (15 s) ─────────────────────────────────
        page.locator(".card", has_text="Comportement inhabituel").first.click()
        page.wait_for_timeout(700)
        highlight(page, ".card.open")
        page.wait_for_timeout(14300)

        # ── Scène 8 : conclusion (7 s) ──────────────────────────────────────
        page.goto((ASSETS / "outro.html").as_uri())
        page.wait_for_timeout(7000)

        context.close()
        browser.close()

        vids = sorted(OUTDIR.glob("*.webm"), key=lambda f: f.stat().st_mtime)
        if not vids:
            print("ERREUR: aucune vidéo produite", file=sys.stderr)
            sys.exit(1)
        final = vids[-1]
        target = OUTDIR / "t3shield_demo_no_captions.webm"
        final.replace(target)
        print(f"OK: {target}")


if __name__ == "__main__":
    main()
