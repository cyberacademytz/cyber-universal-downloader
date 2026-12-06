# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Visual design: one CSS template rendered for a dark ("Midnight") and a light ("Daylight") palette.

Colours come from the logo: deep navy, electric blue, cyan and lime green.
The active palette is chosen with the ``cud-dark`` / ``cud-light`` class on the window.
"""

from __future__ import annotations

from string import Template

PALETTES = {
    "cud-dark": dict(
        bg="#060b16", bg2="#0a1324", side="#08101f", card="rgba(255,255,255,0.055)",
        card_hover="rgba(255,255,255,0.09)", line="rgba(255,255,255,0.10)", text="#eaf2ff",
        dim="#8da2c2", accent="#21c8ff", accent2="#7cf34a", on_accent="#031321",
        field="rgba(255,255,255,0.07)", glow="rgba(33,200,255,0.35)", ok="#5df2a0",
        warn="#ffc857", bad="#ff6b7a", trough="rgba(255,255,255,0.10)",
        nav_active="rgba(33,200,255,0.16)", scrim="rgba(4,9,20,0.86)",
    ),
    "cud-light": dict(
        bg="#eaf1fa", bg2="#f6f9fd", side="#ffffff", card="#ffffff",
        card_hover="#f1f6fd", line="rgba(13,27,46,0.12)", text="#0d1b2e",
        dim="#52678a", accent="#0a84e8", accent2="#35b81f", on_accent="#ffffff",
        field="#eef3fa", glow="rgba(10,132,232,0.28)", ok="#12915a",
        warn="#b97a00", bad="#d12f45", trough="rgba(13,27,46,0.10)",
        nav_active="rgba(10,132,232,0.12)", scrim="rgba(255,255,255,0.88)",
    ),
}

_TEMPLATE = Template("""
window.$p { background-color: $bg; color: $text; }
window.$p headerbar { background: $bg; border: none; box-shadow: none; color: $text; min-height: 44px; padding: 0 10px; }
window.$p .window-title { color: $dim; font-weight: 700; font-size: 12px; letter-spacing: 1px; }
window.$p button.wm-btn { min-width: 30px; min-height: 30px; padding: 0; margin: 0 3px; border-radius: 15px;
    background: $card; border: 1px solid $line; box-shadow: none; color: $text; font-size: 13px; }
window.$p button.wm-btn label { color: $text; }
window.$p button.wm-btn:hover { background: $card_hover; }
window.$p button.wm-close:hover { background: #e5484d; border-color: #e5484d; }
window.$p button.wm-close:hover label { color: #ffffff; }
window.$p .content { background-image: linear-gradient(160deg, $bg 0%, $bg2 100%); }
window.$p label { color: $text; }
window.$p .dim-label, window.$p .dim { color: $dim; opacity: 1; }

/* ---------- sidebar ---------- */
window.$p .sidebar { background-color: $side; border-right: 1px solid $line; padding: 18px 12px; }
window.$p .brand-name { font-size: 15px; font-weight: 800; letter-spacing: 0.4px; }
window.$p .brand-tag { font-size: 11px; color: $dim; }
window.$p button.nav-item { background: transparent; border: none; box-shadow: none; border-radius: 12px;
    padding: 11px 14px; color: $dim; font-weight: 600; }
window.$p button.nav-item:hover { background: $card_hover; color: $text; }
window.$p button.nav-item.active { background: $nav_active; color: $accent; }
window.$p .summary { background: $card; border: 1px solid $line; border-radius: 14px; padding: 12px 14px; }
window.$p .summary-big { font-size: 20px; font-weight: 800; color: $accent; }

/* ---------- typography ---------- */
window.$p .page-title { font-size: 30px; font-weight: 800; }
window.$p .page-sub { color: $dim; font-size: 14px; }
window.$p .section-title { font-size: 12px; font-weight: 800; letter-spacing: 1.5px; color: $dim; }
window.$p .row-title { font-weight: 700; font-size: 14px; }

/* ---------- hero ---------- */
window.$p .hero { border-radius: 22px; border: 1px solid $line; }
window.$p .hero-scrim { background-image: linear-gradient(90deg, $scrim 0%, alpha($bg, 0.0) 100%);
    border-radius: 22px; padding: 26px 30px; }
window.$p .hero-title { font-size: 40px; font-weight: 800; letter-spacing: 0.5px; }
window.$p .hero-sub { color: $dim; font-size: 14px; }

/* ---------- link bar ---------- */
window.$p .url-bar { background: $field; border: 2px solid $line; border-radius: 40px; padding: 6px 8px 6px 20px;
    transition: all 150ms ease; }
window.$p .url-bar:focus-within { border-color: $accent; box-shadow: 0 0 0 4px $glow; }
window.$p .url-bar entry, window.$p .url-bar entry:focus { background: transparent; border: none; box-shadow: none;
    outline: none; font-size: 18px; min-height: 46px; color: $text; }
window.$p .url-bar image { color: $accent; }
window.$p .status-chip { background: $card; border: 1px solid $line; border-radius: 20px; padding: 5px 14px;
    font-size: 12px; color: $dim; }
window.$p .status-chip.good { color: $ok; border-color: alpha($ok, 0.5); }
window.$p .status-chip.warn { color: $warn; border-color: alpha($warn, 0.5); }

/* ---------- platform logos ---------- */
window.$p togglebutton.chip { background: transparent; border: 2px solid transparent; border-radius: 16px;
    padding: 6px; box-shadow: none; opacity: 0.8; transition: all 140ms ease; }
window.$p togglebutton.chip:hover { background: $card_hover; opacity: 1; }
window.$p togglebutton.chip:checked { background: $nav_active; border-color: $accent; opacity: 1;
    box-shadow: 0 0 14px $glow; }
window.$p .chip-caption { color: $accent; font-weight: 800; font-size: 12px; letter-spacing: 1px; }

/* ---------- cards & rows ---------- */
window.$p .card { background: $card; border: 1px solid $line; border-radius: 18px; padding: 16px; }
window.$p .banner { background: alpha($accent, 0.14); border: 1px solid alpha($accent, 0.45); border-radius: 16px;
    padding: 10px 16px; }
window.$p .dest-bar { background: $field; border: 1px solid $line; border-radius: 14px; padding: 4px 6px 4px 14px; }
window.$p .dest-bar entry { background: transparent; border: none; box-shadow: none; outline: none; color: $text; }
window.$p .dl-card { background: $card; border: 1px solid $line; border-radius: 18px; padding: 14px 16px;
    margin: 5px 2px; transition: all 150ms ease; }
window.$p .dl-card:hover { background: $card_hover; border-color: alpha($accent, 0.5); }
window.$p .kind-badge { background-image: linear-gradient(135deg, alpha($accent, 0.30), alpha($accent2, 0.22));
    border-radius: 14px; min-width: 44px; min-height: 44px; }
window.$p .kind-badge image { color: $accent; }
window.$p listbox, window.$p listbox row { background: transparent; }
window.$p listbox row { padding: 0; }
window.$p .error-text { color: $bad; font-size: 12px; }

/* ---------- status pills ---------- */
window.$p .pill { border-radius: 12px; padding: 2px 10px; font-size: 11px; font-weight: 800; letter-spacing: 0.5px; }
window.$p .pill-running   { background: alpha($accent, 0.20); color: $accent; }
window.$p .pill-queued    { background: alpha($warn, 0.18);   color: $warn; }
window.$p .pill-paused    { background: alpha($warn, 0.18);   color: $warn; }
window.$p .pill-completed { background: alpha($ok, 0.18);     color: $ok; }
window.$p .pill-failed    { background: alpha($bad, 0.20);    color: $bad; }
window.$p .pill-canceled  { background: $trough;              color: $dim; }

/* ---------- progress ---------- */
window.$p progressbar trough { background: $trough; border-radius: 8px; min-height: 8px; border: none; }
window.$p progressbar progress { background-image: linear-gradient(90deg, $accent, $accent2); border-radius: 8px;
    min-height: 8px; border: none; box-shadow: 0 0 10px $glow; }

/* ---------- buttons ---------- */
window.$p button.download-button { background-image: linear-gradient(135deg, $accent 0%, $accent2 100%);
    color: $on_accent; border: none; border-radius: 40px; min-height: 58px; padding: 0 40px;
    font-size: 18px; font-weight: 800; box-shadow: 0 8px 24px $glow; transition: all 150ms ease; }
window.$p button.download-button label { color: $on_accent; }
window.$p button.download-button:hover { box-shadow: 0 10px 32px $glow; }
window.$p button.download-button:disabled { opacity: 0.5; }
window.$p button.suggested-action { background-image: linear-gradient(135deg, $accent, $accent2); color: $on_accent;
    border: none; border-radius: 12px; font-weight: 700; }
window.$p button.suggested-action label { color: $on_accent; }
window.$p button.soft { background: $card; border: 1px solid $line; border-radius: 12px; box-shadow: none; color: $text; }
window.$p button.soft:hover { background: $card_hover; }
window.$p button.round-icon { border-radius: 20px; min-width: 38px; min-height: 38px; padding: 0; }
window.$p .segmented button { background: $card; border: 1px solid $line; box-shadow: none; color: $dim;
    padding: 8px 18px; font-weight: 700; }
window.$p .segmented button:checked { background-image: linear-gradient(135deg, $accent, $accent2); color: $on_accent; }
window.$p .segmented button:checked label { color: $on_accent; }
window.$p .segmented button:first-child { border-radius: 12px 0 0 12px; }
window.$p .segmented button:last-child { border-radius: 0 12px 12px 0; }

/* ---------- misc ---------- */
window.$p .toast { background: $text; color: $bg; border-radius: 24px; padding: 11px 22px; font-weight: 700;
    box-shadow: 0 8px 28px rgba(0,0,0,0.4); }
window.$p .toast label { color: $bg; }
window.$p .empty-state image { color: alpha($accent, 0.55); }
window.$p .empty-title { font-size: 16px; font-weight: 700; }
window.$p .onboard-card { background: $card; border: 1px solid $line; border-radius: 26px; padding: 30px 34px; }
window.$p .callout { background: alpha($accent2, 0.12); border: 1px solid alpha($accent2, 0.5);
    border-radius: 16px; padding: 14px 18px; font-size: 16px; font-weight: 700; }
window.$p dropdown, window.$p spinbutton, window.$p entry { border-radius: 10px; }
""")


def build_css() -> bytes:
    """Return the full stylesheet (both palettes) as UTF-8 bytes."""
    return "\n".join(_TEMPLATE.substitute(p=name, **colors) for name, colors in PALETTES.items()).encode()
