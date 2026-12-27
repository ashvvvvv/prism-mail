"""First-paint themes for the account portal and script-free MCP consent page."""

from typing import NamedTuple

import wordmark_assets


class PortalTheme(NamedTuple):
    edition: str
    mode: str
    wordmark: str
    css: str


# Canvas, sheet, inset, ink, secondary, muted, accent, action and action text.
# Keep the edition pair together so system mode uses the same values as explicit modes.
_PALETTES = {
    "v2": (
        "#efefe9 #fafaf8 #eeeee9 #141417 #52525b #666670 #225cc9 #161619 #ffffff",
        "#08080a #0e0e11 #1a1a20 #f4f4f6 #b2b2bc #9999a5 #8eb7ff #f4f4f6 #09090b",
    ),
    "apple": (
        "#eef1f8 #ffffff #f2f2f7 #1d1d1f #515156 #65656d #0066cc #0066cc #ffffff",
        "#121318 #1c1c1e #2c2c2e #f5f5f7 #c7c7cc #aaaab2 #69b4ff #69b4ff #07182a",
    ),
    "editorial": (
        "#F5F2EB #FAF8F4 #ede9df #171614 #3F3C37 #6E6A63 #b43e26 #171614 #FAF8F4",
        "#141311 #1B1917 #26221f #EDE8DF #BDB6AA #aaa297 #fa8065 #EDE8DF #141311",
    ),
    "decode": (
        "#eaecef #ffffff #f2f3f5 #121212 #55595f #60666d #0a63c9 #121212 #ffffff",
        "#101113 #18191b #222326 #f5f6f7 #bfc4cb #a0a7b1 #74b5ff #f5f6f7 #121212",
    ),
}
_TOKENS = "bg surface sunken text text-2 muted accent btn-bg btn-ink".split()

# Match the mail shells and the edition-specific inks in wordmark_assets.
_DETAILS = {
    "v2": (
        "--prism-dot:#2563eb;--grid-line:rgba(0,0,0,.032);",
        "--prism-dot:#60A5FA;--grid-line:rgba(255,255,255,.028);",
    ),
    "apple": (
        """
        --wordmark-start:#20232a;--wordmark-end:#2e68a8;--wordmark-opacity:.88;
        --wallpaper:
          radial-gradient(120% 90% at 0% 0%, rgba(186,218,255,.55), rgba(235,238,252,.36) 42%, transparent 72%),
          radial-gradient(95% 85% at 18% 100%, rgba(214,206,255,.42), rgba(244,245,250,.3) 50%, transparent 80%),
          linear-gradient(#eef1f8,#f5f5f7);
        --window:rgba(255,255,255,.78);--window-line:rgba(255,255,255,.88);--toolbar:rgba(248,248,251,.84);
        """,
        """
        --wordmark-start:#f2f4f8;--wordmark-end:#84b8f5;--wordmark-opacity:.92;
        --wallpaper:
          radial-gradient(120% 90% at 0% 0%, rgba(16,52,106,.52), rgba(24,26,42,.45) 45%, transparent 75%),
          radial-gradient(95% 85% at 15% 100%, rgba(58,36,98,.38), rgba(22,22,26,.4) 55%, transparent 82%),
          linear-gradient(#121318,#1c1c1e);
        --window:rgba(30,30,34,.76);--window-line:rgba(255,255,255,.14);--toolbar:rgba(34,34,37,.84);
        """,
    ),
    "editorial": ("--vermilion:#C84B31;", "--vermilion:#E05A3F;"),
    "decode": ("--signal:#1783ff;", "--signal:#1a8bff;"),
}

_COMMON = """
:root {
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  --display: var(--sans);
  --radius: 14px;
  --control: 8px;
  --knob: var(--surface);
  --bg-glass: var(--bg);
  --hover: var(--sunken);
  --line: var(--sunken);
  --line-strong: var(--muted);
  --accent-soft: var(--sunken);
  --ring: var(--accent);
  --danger-soft: var(--sunken);
  --ok-soft: var(--sunken);
  --amber-soft: var(--sunken);
}
@supports (color: color-mix(in srgb, red, blue)) {
  :root {
    --bg-glass: color-mix(in srgb, var(--bg) 88%, transparent);
    --hover: color-mix(in srgb, var(--text) 6%, transparent);
    --line: color-mix(in srgb, var(--text) 12%, transparent);
    --line-strong: color-mix(in srgb, var(--text) 24%, transparent);
    --accent-soft: color-mix(in srgb, var(--accent) 10%, transparent);
    --ring: color-mix(in srgb, var(--accent) 26%, transparent);
    --danger-soft: color-mix(in srgb, var(--danger) 10%, transparent);
    --ok-soft: color-mix(in srgb, var(--ok) 10%, transparent);
    --amber-soft: color-mix(in srgb, var(--amber) 10%, transparent);
  }
}
:root[data-edition="editorial"] {
  --display: Georgia, "Songti SC", "Noto Serif SC", SimSun, serif;
  --radius: 3px;
  --control: 3px;
}
:root[data-edition="apple"] { --radius: 20px; --control: 12px; }
:root[data-edition="decode"] { --radius: 10px; --control: 6px; }
.wordmark { display: inline-flex; color: var(--text); flex: none; }
.wordmark > svg { display: block; width: auto; height: 17px; }
[data-edition="editorial"] .wordmark > svg, [data-edition="apple"] .wordmark > svg { height: 22px; }
[data-edition="decode"] .wordmark > svg { height: 24px; }
[data-edition="apple"] body { background: var(--wallpaper) fixed; }
html[data-edition="apple"] .glass {
  background: var(--window); border-color: var(--window-line);
  -webkit-backdrop-filter: saturate(1.6) blur(24px);
  backdrop-filter: saturate(1.6) blur(24px);
}
@media (prefers-reduced-transparency: reduce) {
  html[data-edition="apple"] .glass { background: var(--surface); }
}
"""


def portal_theme(edition, mode) -> PortalTheme:
    """Only interpolate built-in styles and artwork, never raw preference strings."""
    if not isinstance(edition, str) or edition not in _PALETTES:
        edition = "v2"
    if mode not in ("light", "dark", "system"):
        mode = "system"
    wordmark = getattr(wordmark_assets, f"WORDMARK_{edition.upper()}_SVG")
    # Inline SVGs inherit the namespace from the HTML parser.
    wordmark = wordmark.replace(' xmlns="http://www.w3.org/2000/svg"', "")
    light, dark = (
        "".join(f"--{name}:{value};" for name, value in zip(_TOKENS, row.split())) + details
        for row, details in zip(_PALETTES[edition], _DETAILS[edition])
    )
    light += "color-scheme:light;--danger:#b42336;--ok:#17633e;--amber:#884204;--shadow:0 16px 40px #18182012;"
    dark += "color-scheme:dark;--danger:#ff929b;--ok:#72dba1;--amber:#f1b55c;--shadow:0 16px 48px #0006;"
    css = (
        f":root{{{light}}}\n"
        f':root[data-theme="dark"]{{{dark}}}\n'
        f'@media(prefers-color-scheme:dark){{:root[data-theme="system"]{{{dark}}}}}\n'
    )
    return PortalTheme(edition, mode, wordmark, css + _COMMON)
