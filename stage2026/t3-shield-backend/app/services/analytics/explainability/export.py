"""Report exports — JSON for machines, self-contained HTML for humans.

Design decisions:
  - JSON is the pydantic serialization of AdvancedExplanation (round-trips
    losslessly through `AdvancedExplanation.model_validate_json`).
  - HTML is FULLY self-contained: inline CSS, inline SVG diverging bar
    chart, zero external assets or URLs — it must open from a USB stick in
    an air-gapped control room. Native SVG <title> tooltips keep hover
    details without any JavaScript.
  - Dark mode: colors are CSS custom properties selected per mode via
    `prefers-color-scheme` (plus a `data-theme` override hook). The
    diverging pair blue↔red (light #2a78d6/#e34948, dark #3987e5/#e66767)
    and surfaces were validated for CVD separation and contrast in BOTH
    modes; positive contributions (score pushed up = risk) are red,
    negative (score pulled down) are blue.
  - Accessibility: bar identity is never color-alone (each bar carries its
    label + signed value in the tooltip, top bars are direct-labeled) and a
    full table view of the contributions follows the chart.
  - All text is escaped; user-facing strings are French.
"""

import html
import json
from pathlib import Path

from app.services.analytics.explain import FEATURE_LABELS
from app.services.analytics.explainability.report import AdvancedExplanation

_MAX_BARS = 12       # readable cap; the table below always shows everything
_DIRECT_LABELS = 3   # only the strongest bars get an end label (no ink spam)

_METHOD_LABEL_FR = {"shap": "SHAP", "lime": "LIME", "permutation": "ablation / permutation"}

_CSS = """
:root {
  color-scheme: light;
  --page: #f9f9f7; --surface: #fcfcfb;
  --ink: #0b0b0b; --ink-2: #52514e; --muted: #898781;
  --grid: #e1e0d9; --axis: #c3c2b7; --border: rgba(11,11,11,0.10);
  --pos: #e34948; --neg: #2a78d6;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --page: #0d0d0d; --surface: #1a1a19;
    --ink: #ffffff; --ink-2: #c3c2b7; --muted: #898781;
    --grid: #2c2c2a; --axis: #383835; --border: rgba(255,255,255,0.10);
    --pos: #e66767; --neg: #3987e5;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --page: #0d0d0d; --surface: #1a1a19;
  --ink: #ffffff; --ink-2: #c3c2b7; --muted: #898781;
  --grid: #2c2c2a; --axis: #383835; --border: rgba(255,255,255,0.10);
  --pos: #e66767; --neg: #3987e5;
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 24px; background: var(--page); color: var(--ink);
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  font-size: 14px; line-height: 1.5;
}
.card {
  max-width: 760px; margin: 0 auto; background: var(--surface);
  border: 1px solid var(--border); border-radius: 8px; padding: 24px;
}
h1 { font-size: 18px; margin: 0 0 4px; }
h2 { font-size: 14px; margin: 24px 0 8px; color: var(--ink); }
.meta { color: var(--ink-2); margin: 0 0 2px; }
.meta b { color: var(--ink); font-weight: 600; }
.badge {
  display: inline-block; padding: 1px 8px; border: 1px solid var(--border);
  border-radius: 999px; font-size: 12px; color: var(--ink-2);
}
ul.why { margin: 4px 0 0; padding-left: 20px; }
ul.why li { margin: 2px 0; }
p.how { color: var(--ink-2); margin: 4px 0 0; }
.legend { display: flex; gap: 16px; font-size: 12px; color: var(--ink-2); margin: 4px 0 8px; }
.legend .swatch {
  display: inline-block; width: 10px; height: 10px; border-radius: 2px;
  margin-right: 5px; vertical-align: baseline;
}
svg { display: block; width: 100%; height: auto; }
svg text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
.axis-line { stroke: var(--axis); stroke-width: 1; }
.grid-line { stroke: var(--grid); stroke-width: 1; }
.bar-pos { fill: var(--pos); }
.bar-neg { fill: var(--neg); }
.lbl { fill: var(--ink-2); font-size: 12px; }
.val { fill: var(--ink); font-size: 11px; font-weight: 600; }
.tick { fill: var(--muted); font-size: 10px; }
table { border-collapse: collapse; width: 100%; margin-top: 8px; font-size: 13px; }
th { text-align: left; color: var(--muted); font-weight: 600; border-bottom: 1px solid var(--axis); }
th, td { padding: 4px 8px; }
td { border-bottom: 1px solid var(--grid); }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.dir-hausse { color: var(--pos); font-weight: 600; }
.dir-baisse { color: var(--neg); font-weight: 600; }
.footer { margin-top: 16px; font-size: 12px; color: var(--muted); }
"""


def to_json(report: AdvancedExplanation) -> str:
    """Lossless JSON (see AdvancedExplanation.model_validate_json)."""
    return report.model_dump_json(indent=2)


def save_json(report: AdvancedExplanation, path: str | Path) -> Path:
    p = Path(path)
    p.write_text(to_json(report), encoding="utf-8")
    return p


def _bar_path(x0: float, y: float, width: float, height: float, positive: bool) -> str:
    """Bar anchored square at the baseline, 4px-rounded at the data end."""
    r = min(4.0, abs(width), height / 2)
    w = abs(width)
    if positive:
        return (
            f"M {x0:.1f} {y:.1f} h {w - r:.1f} a {r:.1f} {r:.1f} 0 0 1 {r:.1f} {r:.1f} "
            f"v {height - 2 * r:.1f} a {r:.1f} {r:.1f} 0 0 1 {-r:.1f} {r:.1f} "
            f"h {-(w - r):.1f} z"
        )
    return (
        f"M {x0:.1f} {y:.1f} h {-(w - r):.1f} a {r:.1f} {r:.1f} 0 0 0 {-r:.1f} {r:.1f} "
        f"v {height - 2 * r:.1f} a {r:.1f} {r:.1f} 0 0 0 {r:.1f} {r:.1f} "
        f"h {w - r:.1f} z"
    )


def _svg_chart(report: AdvancedExplanation) -> str:
    """Diverging horizontal bar chart of contributions, as inline SVG."""
    ranked = sorted(report.contributions, key=lambda c: -abs(c.contribution))
    bars = [c for c in ranked if abs(c.contribution) > 1e-12][:_MAX_BARS]
    if not bars:
        return '<p class="how">Aucune contribution significative à tracer.</p>'

    gutter, plot_w, row_h, bar_h, pad_top = 190.0, 420.0, 26.0, 14.0, 8.0
    height = pad_top * 2 + row_h * len(bars) + 16
    center = gutter + plot_w / 2
    max_abs = max(abs(c.contribution) for c in bars)
    # 56px reserved past the longest bar so direct value labels never clip.
    scale = (plot_w / 2 - 56) / max_abs

    parts: list[str] = [
        f'<svg viewBox="0 0 {gutter + plot_w + 10:.0f} {height:.0f}" role="img" '
        f'aria-label="Contributions des caractéristiques au score">'
    ]
    body_h = row_h * len(bars)
    parts.append(
        f'<line class="axis-line" x1="{center:.1f}" y1="{pad_top:.1f}" '
        f'x2="{center:.1f}" y2="{pad_top + body_h:.1f}"/>'
    )
    for c, frac in ((-max_abs, -1.0), (max_abs, 1.0)):
        gx = center + frac * max_abs * scale
        parts.append(
            f'<line class="grid-line" x1="{gx:.1f}" y1="{pad_top:.1f}" '
            f'x2="{gx:.1f}" y2="{pad_top + body_h:.1f}"/>'
        )
        parts.append(
            f'<text class="tick" x="{gx:.1f}" y="{pad_top + body_h + 12:.1f}" '
            f'text-anchor="middle">{c:+.3f}</text>'
        )

    for i, c in enumerate(bars):
        y = pad_top + i * row_h
        y_bar = y + (row_h - bar_h) / 2
        label = html.escape(FEATURE_LABELS.get(c.feature, c.feature))
        positive = c.contribution >= 0
        w = abs(c.contribution) * scale
        cls = "bar-pos" if positive else "bar-neg"
        tooltip = html.escape(
            f"{c.feature} — valeur {c.value:g}, contribution {c.contribution:+.4f}"
        )
        parts.append("<g>")
        parts.append(f"<title>{tooltip}</title>")
        parts.append(
            f'<text class="lbl" x="{gutter - 8:.1f}" y="{y + row_h / 2 + 4:.1f}" '
            f'text-anchor="end">{label}</text>'
        )
        if w >= 1.0:
            parts.append(f'<path class="{cls}" d="{_bar_path(center, y_bar, w, bar_h, positive)}"/>')
        if i < _DIRECT_LABELS:
            end_x = center + (w + 6 if positive else -(w + 6))
            anchor = "start" if positive else "end"
            parts.append(
                f'<text class="val" x="{end_x:.1f}" y="{y + row_h / 2 + 4:.1f}" '
                f'text-anchor="{anchor}">{c.contribution:+.3f}</text>'
            )
        parts.append("</g>")
    parts.append("</svg>")
    return "".join(parts)


def to_html(report: AdvancedExplanation) -> str:
    """Fully self-contained HTML report (no external assets, dark-mode ready)."""
    esc = html.escape
    why_items = "".join(f"<li>{esc(line)}</li>" for line in report.why)
    context_bits: list[str] = []
    if report.rule_id:
        context_bits.append(f'<p class="meta">Règle : <b>{esc(report.rule_id)}</b></p>')
    if report.anomaly_id:
        context_bits.append(f'<p class="meta">Anomalie : <b>{esc(report.anomaly_id)}</b></p>')
    if report.v2_summary:
        context_bits.append(f'<p class="meta">Résumé V2 : {esc(report.v2_summary)}</p>')

    rows = "".join(
        "<tr>"
        f"<td>{esc(FEATURE_LABELS.get(c.feature, c.feature))}</td>"
        f"<td>{esc(c.feature)}</td>"
        f'<td class="num">{c.value:g}</td>'
        f'<td class="num">{c.contribution:+.4f}</td>'
        f'<td class="dir-{c.direction}">{c.direction}</td>'
        "</tr>"
        for c in sorted(report.contributions, key=lambda c: -abs(c.contribution))
    )

    generated = report.generated_at.strftime("%Y-%m-%d %H:%M:%S %Z").strip()
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Explication — {esc(report.device_id)}</title>
<style>{_CSS}</style>
</head>
<body>
<div class="card">
  <h1>Explication de l'anomalie — appareil {esc(report.device_id)}</h1>
  <p class="meta">Score d'anomalie : <b>{report.score:.3f}</b> ·
     Confiance (heuristique) : <b>{report.model_confidence * 100:.0f}%</b> ·
     Méthode : <span class="badge">{esc(_METHOD_LABEL_FR.get(report.method, report.method))}</span></p>
  {"".join(context_bits)}
  <h2>Pourquoi</h2>
  <ul class="why">{why_items or "<li>Aucun facteur saillant.</li>"}</ul>
  <h2>Comment</h2>
  <p class="how">{esc(report.how)}</p>
  <h2>Contributions par caractéristique</h2>
  <div class="legend">
    <span><span class="swatch" style="background: var(--pos)"></span>augmente le score (risque)</span>
    <span><span class="swatch" style="background: var(--neg)"></span>diminue le score</span>
  </div>
  {_svg_chart(report)}
  <table>
    <thead><tr><th>Caractéristique</th><th>Clé</th><th>Valeur</th><th>Contribution</th><th>Sens</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <p class="footer">Généré le {esc(generated)} — la confiance est une heuristique
     (distance au seuil + stabilité locale), pas une probabilité.</p>
</div>
</body>
</html>
"""


def save_html(report: AdvancedExplanation, path: str | Path) -> Path:
    p = Path(path)
    p.write_text(to_html(report), encoding="utf-8")
    return p


def from_json(payload: str) -> AdvancedExplanation:
    """Inverse of to_json (kept next to it for discoverability)."""
    json.loads(payload)  # clearer error on malformed JSON than pydantic's
    return AdvancedExplanation.model_validate_json(payload)
