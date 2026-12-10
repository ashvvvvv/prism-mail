"""
Sanitization, anti-prompt-injection cloaking defenses, visible-DOM link extraction,
and untrusted content framing shared by PrismMail's `/api/agent/*` REST routes and `/mcp` server.

All HTML/CSS scanning uses strict O(N) linear passes (zero quadratic/backtracking regexes)
safe to run synchronously on the 2 MB email ingestion path.
"""

from difflib import SequenceMatcher
import html
from html.parser import HTMLParser
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

# Hard bounds for stylesheet & inline-style inspection (O(N) worst-case caps)
MAX_HTML_PARSE_CHARS = 2_000_000
MAX_STYLESHEET_BYTES = 65_536
MAX_STYLESHEET_RULES = 2_000
MAX_INLINE_STYLE_CHARS = 4_096

# Strip Unicode Tags (U+E0000..U+E007F), Bidi controls/overrides, zero-width & soft-hyphen chars,
# and ASCII control chars other than \t, \n, \r.
_INVISIBLE_CHARS_RE = re.compile(
    r"["
    r"\x00-\x08\x0b\x0c\x0e-\x1f\x7f"
    r"\u00ad\u034f\u061c\u180e"
    r"\u200b-\u200f"
    r"\u202a-\u202e"
    r"\u2060-\u2064"
    r"\u2066-\u206f"
    r"\ufeff\ufff9-\ufffb"
    r"\U000e0000-\U000e007f"
    r"]+"
)

_HTML_SKIP_TAGS = {
    "script", "style", "head", "title", "svg", "noscript",
    "template", "iframe", "object", "embed", "applet", "canvas",
}
_HTML_BLOCK_TAGS = {
    "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "section", "article", "header", "footer", "hr",
    "table", "ul", "ol", "pre",
}
_HTML_SCOPE_BARRIER_TAGS = {
    "div", "p", "table", "thead", "tbody", "tfoot", "tr", "td", "th",
    "section", "article", "aside", "main", "nav", "header", "footer",
    "blockquote", "ul", "ol", "li", "dl", "dt", "dd", "details", "summary",
    "figure", "figcaption", "form", "fieldset", "pre",
    "h1", "h2", "h3", "h4", "h5", "h6",
}
_HTML_VOID_TAGS = {
    "br", "hr", "img", "input", "meta", "link", "area", "base",
    "col", "embed", "param", "source", "track", "wbr",
}
_MAX_ENDTAG_SCAN = 32

_CSS_HEX_ESCAPE_RE = re.compile(r"\\([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?")
_CSS_CHAR_ESCAPE_RE = re.compile(r"\\([^\r\n\f0-9a-fA-F])")
_CLASS_SELECTOR_RE = re.compile(r"^\.([a-zA-Z0-9_-]{1,128})$")
_ID_SELECTOR_RE = re.compile(r"^#([a-zA-Z0-9_-]{1,128})$")

# All style property regexes operate strictly on comment-stripped CSS declarations capped at <= 4096 chars.
_HIDDEN_STYLE_RE = re.compile(
    r"(?:"
    r"display\s*:\s*none\b"
    r"|visibility\s*:\s*(?:hidden|collapse)\b"
    r"|opacity\s*:\s*(?:0+(?:\.0+)?|\.0+|0*\.0[0-2])%?(?![0-9.])"
    r"|font-size\s*:\s*(?:0+(?:\.0+)?|\.0+|1(?:\.0+)?)(?:px|pt|em|rem|%|vw|vh|vmin|vmax|ch|ex)?(?![0-9.a-zA-Z])"
    r"|max-height\s*:\s*(?:0+(?:\.0+)?|\.0+)(?:px|pt|em|rem|%|vh)?(?![0-9.a-zA-Z])"
    r"|max-width\s*:\s*(?:0+(?:\.0+)?|\.0+)(?:px|pt|em|rem|%|vw)?(?![0-9.a-zA-Z])"
    r"|clip-path\s*:\s*inset\(\s*(?:100%|50%)"
    r"|clip\s*:\s*rect\(\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*\)"
    r"|transform\s*:\s*scale[XY3d]*\(\s*0(?:\.0+)?\s*(?:,|\))"
    r"|color\s*:\s*transparent\b"
    r"|color\s*:\s*rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*0(?:\.0+)?\s*\)"
    r"|(?:left|top|text-indent|margin-left|margin-top)\s*:\s*-\s*[1-9]\d{3,}(?:\.\d+)?(?:px|pt|em|rem|vw|vh)?\b"
    r")",
    re.IGNORECASE,
)
_ZERO_HEIGHT_RE = re.compile(
    r"(?:^|;)\s*(?:max-)?height\s*:\s*(?:0+(?:\.0+)?|\.0+|1(?:\.0+)?)(?:px|pt|em|rem|%|vh)?(?![0-9.a-zA-Z])",
    re.IGNORECASE,
)
_ZERO_WIDTH_RE = re.compile(
    r"(?:^|;)\s*(?:max-)?width\s*:\s*(?:0+(?:\.0+)?|\.0+|1(?:\.0+)?)(?:px|pt|em|rem|%|vw)?(?![0-9.a-zA-Z])",
    re.IGNORECASE,
)
_ZERO_LINE_HEIGHT_RE = re.compile(
    r"(?:^|;)\s*line-height\s*:\s*(?:0+(?:\.0+)?|\.0+)(?:px|pt|em|rem|%)?(?![0-9.a-zA-Z])",
    re.IGNORECASE,
)
_OVERFLOW_HIDDEN_RE = re.compile(r"overflow(?:-[xy])?\s*:\s*(?:hidden|clip)\b", re.IGNORECASE)

_COLOR_PROP_RE = re.compile(r"(?:^|;)\s*color\s*:\s*([^;!]{1,128})", re.IGNORECASE)
_BG_PROP_RE = re.compile(r"(?:^|;)\s*background(?:-color)?\s*:\s*([^;!]{1,128})", re.IGNORECASE)
_HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{3,8})\b")
_RGB_COLOR_RE = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+))?\s*\)", re.IGNORECASE)

_NAMED_COLORS: Dict[str, Tuple[int, int, int]] = {
    "white": (255, 255, 255),
    "snow": (255, 250, 250),
    "ivory": (255, 255, 240),
    "ghostwhite": (248, 248, 255),
    "whitesmoke": (245, 245, 245),
    "floralwhite": (255, 250, 240),
    "black": (0, 0, 0),
    "red": (255, 0, 0),
    "blue": (0, 0, 255),
    "green": (0, 128, 0),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
}

_IGNORE_LINK_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".woff", ".woff2", ".ico")
_IGNORE_LINK_HOSTS = ("www.w3.org", "schemas.microsoft.com", "fonts.googleapis.com", "fonts.gstatic.com")
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s\"'<>)\]]+", re.IGNORECASE)
_WORD_TOKEN_RE = re.compile(r"[a-z0-9]{2,}|[\u4e00-\u9fff]", re.IGNORECASE)


def strip_invisible_chars(text: Optional[str]) -> str:
    """Remove Unicode Tag chars, Bidi overrides, zero-width characters, and control chars."""
    if not text:
        return ""
    cleaned = text.replace("\xa0", " ")
    return _INVISIBLE_CHARS_RE.sub("", cleaned)


def _strip_css_comments_linear(raw_css: str) -> str:
    """Strict O(N) `str.find` CSS comment stripper (immune to 1M unclosed `/*` DoS)."""
    if not raw_css or "/*" not in raw_css:
        return raw_css
    out: List[str] = []
    pos = 0
    n = len(raw_css)
    while pos < n:
        start = raw_css.find("/*", pos)
        if start == -1:
            out.append(raw_css[pos:])
            break
        if start > pos:
            out.append(raw_css[pos:start])
        end = raw_css.find("*/", start + 2)
        if end == -1:
            # Unclosed CSS comment discards trailing remainder in O(1)
            break
        pos = end + 2
    return "".join(out)


def normalize_css_style(raw_style: str) -> str:
    if not raw_style:
        return ""
    bounded = raw_style[:MAX_INLINE_STYLE_CHARS] if len(raw_style) > MAX_INLINE_STYLE_CHARS else raw_style
    s = _strip_css_comments_linear(bounded)

    if "\\" in s:
        def _hex_repl(m: re.Match) -> str:
            cp = int(m.group(1), 16)
            if cp == 0 or cp > 0x10FFFF or (0xD800 <= cp <= 0xDFFF):
                return "\uFFFD"
            return chr(cp)

        s = _CSS_HEX_ESCAPE_RE.sub(_hex_repl, s)
        s = _CSS_CHAR_ESCAPE_RE.sub(r"\1", s)
        s = _strip_css_comments_linear(s)
    return s


def _parse_css_rgb(raw_val: Optional[str]) -> Optional[Tuple[int, int, int]]:
    if not raw_val:
        return None
    val = raw_val[:128].strip().lower()
    if not val or val in ("transparent", "inherit", "initial", "unset", "currentcolor", "none"):
        return None
    m_rgb = _RGB_COLOR_RE.search(val)
    if m_rgb:
        alpha = m_rgb.group(4)
        if alpha is not None:
            try:
                if float(alpha) <= 0.05:
                    return None
            except ValueError:
                pass
        return (
            min(255, int(m_rgb.group(1))),
            min(255, int(m_rgb.group(2))),
            min(255, int(m_rgb.group(3))),
        )
    m_hex = _HEX_COLOR_RE.search(val)
    if m_hex:
        hx = m_hex.group(1)
        if len(hx) in (3, 4):
            if len(hx) == 4 and int(hx[3] * 2, 16) <= 12:
                return None
            return (int(hx[0] * 2, 16), int(hx[1] * 2, 16), int(hx[2] * 2, 16))
        if len(hx) in (6, 8):
            if len(hx) == 8 and int(hx[6:8], 16) <= 12:
                return None
            return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))
    for tok in val.split():
        if tok in _NAMED_COLORS:
            return _NAMED_COLORS[tok]
    return None


def _colors_nearly_equal(c1: Tuple[int, int, int], c2: Tuple[int, int, int], threshold: int = 18) -> bool:
    return (
        abs(c1[0] - c2[0]) <= threshold
        and abs(c1[1] - c2[1]) <= threshold
        and abs(c1[2] - c2[2]) <= threshold
    )


def _is_style_rule_hidden(raw_decl: str) -> bool:
    clean_style = normalize_css_style(raw_decl)
    if not clean_style:
        return False
    if _HIDDEN_STYLE_RE.search(clean_style):
        return True
    if (
        _ZERO_HEIGHT_RE.search(clean_style)
        or _ZERO_WIDTH_RE.search(clean_style)
        or _ZERO_LINE_HEIGHT_RE.search(clean_style)
    ) and _OVERFLOW_HIDDEN_RE.search(clean_style):
        return True
    m_fg = _COLOR_PROP_RE.search(clean_style)
    m_bg = _BG_PROP_RE.search(clean_style)
    if m_fg and m_bg:
        fg_rgb = _parse_css_rgb(m_fg.group(1))
        bg_rgb = _parse_css_rgb(m_bg.group(1))
        if fg_rgb and bg_rgb and _colors_nearly_equal(fg_rgb, bg_rgb):
            return True
    return False


def _extract_stylesheet_hidden_selectors(bounded_html: str) -> Tuple[set[str], set[str]]:
    """
    Strict O(N) linear scanner for simple `.class` and `#id` selectors marked hidden inside `<style>` blocks.
    Caps total inspected stylesheet bytes at 64 KB and total rules at 2,000.
    """
    hidden_classes: set[str] = set()
    hidden_ids: set[str] = set()
    if not bounded_html:
        return hidden_classes, hidden_ids

    low_html = bounded_html.lower()
    first_style = low_html.find("<style")
    if first_style == -1:
        return hidden_classes, hidden_ids

    n = len(bounded_html)
    pos = first_style
    collected_bytes = 0
    css_chunks: List[str] = []

    while pos < n and collected_bytes < MAX_STYLESHEET_BYTES:
        idx = low_html.find("<style", pos)
        if idx == -1:
            break
        after_tag = idx + 6
        if after_tag < n and low_html[after_tag] not in (" ", "\t", "\r", "\n", "\f", ">", "/"):
            pos = after_tag
            continue
        gt = low_html.find(">", after_tag)
        if gt == -1:
            break
        if gt > idx and low_html[gt - 1] == "/":
            pos = gt + 1
            continue

        content_start = gt + 1
        close_idx = low_html.find("</style", content_start)
        remain_budget = MAX_STYLESHEET_BYTES - collected_bytes
        if close_idx == -1:
            # No `</style` anywhere in the remaining document -> take bounded slice and finish in O(1)
            raw_block = bounded_html[content_start : min(n, content_start + remain_budget)]
            if raw_block:
                css_chunks.append(raw_block)
            break

        take_end = min(close_idx, content_start + remain_budget)
        if take_end > content_start:
            css_chunks.append(bounded_html[content_start:take_end])
            collected_bytes += take_end - content_start

        close_gt = low_html.find(">", close_idx + 7)
        if close_gt == -1:
            break
        pos = close_gt + 1

    if not css_chunks:
        return hidden_classes, hidden_ids

    css_clean = _strip_css_comments_linear("\n".join(css_chunks))
    rule_count = 0
    for chunk in css_clean.split("}"):
        if rule_count >= MAX_STYLESHEET_RULES:
            break
        if "{" not in chunk:
            continue
        selectors_raw, _, decl_raw = chunk.rpartition("{")
        rule_count += 1
        if not decl_raw or not selectors_raw:
            continue
        if not _is_style_rule_hidden(decl_raw[:MAX_INLINE_STYLE_CHARS]):
            continue
        # Only inspect trailing selector list (after any preceding `@media ... {` outer header)
        if "{" in selectors_raw:
            selectors_raw = selectors_raw.rpartition("{")[2]
        for sel in selectors_raw.split(",")[:32]:
            s = sel.strip()
            if not s or len(s) > 130:
                continue
            mc = _CLASS_SELECTOR_RE.match(s)
            if mc:
                hidden_classes.add(mc.group(1).lower())
                continue
            mi = _ID_SELECTOR_RE.match(s)
            if mi:
                hidden_ids.add(mi.group(1).lower())

    return hidden_classes, hidden_ids


def _inspect_element_visibility_and_bg(
    tag: str,
    attrs: List[tuple],
    inherited_bg: Optional[Tuple[int, int, int]],
    hidden_classes: set[str],
    hidden_ids: set[str],
) -> Tuple[bool, Optional[Tuple[int, int, int]]]:
    """Return `(should_skip, effective_bg_rgb)`."""
    eff_bg = inherited_bg
    fg_rgb: Optional[Tuple[int, int, int]] = None
    own_bg: Optional[Tuple[int, int, int]] = None

    for k, v in attrs:
        key = (k or "").lower()
        val = (v or "").strip()
        if key == "hidden":
            return True, eff_bg
        if key == "aria-hidden" and val.lower() == "true":
            return True, eff_bg
        if tag == "input" and key == "type" and val.lower() == "hidden":
            return True, eff_bg
        if key == "class" and hidden_classes and val:
            for cls_tok in val[:1024].lower().split():
                if cls_tok in hidden_classes:
                    return True, eff_bg
        if key == "id" and hidden_ids and val[:256].lower() in hidden_ids:
            return True, eff_bg
        if key == "bgcolor" and val:
            parsed_bg = _parse_css_rgb(val)
            if parsed_bg:
                own_bg = parsed_bg
        if key == "color" and val and fg_rgb is None:
            fg_rgb = _parse_css_rgb(val)
        if key == "style" and val:
            clean_style = normalize_css_style(val)
            if _HIDDEN_STYLE_RE.search(clean_style):
                return True, eff_bg
            if (
                _ZERO_HEIGHT_RE.search(clean_style)
                or _ZERO_WIDTH_RE.search(clean_style)
                or _ZERO_LINE_HEIGHT_RE.search(clean_style)
            ) and _OVERFLOW_HIDDEN_RE.search(clean_style):
                return True, eff_bg
            m_bg = _BG_PROP_RE.search(clean_style)
            if m_bg:
                parsed_bg = _parse_css_rgb(m_bg.group(1))
                if parsed_bg:
                    own_bg = parsed_bg
            m_fg = _COLOR_PROP_RE.search(clean_style)
            if m_fg:
                fg_rgb = _parse_css_rgb(m_fg.group(1))

    if own_bg is not None:
        eff_bg = own_bg

    if fg_rgb is not None:
        compare_bg = eff_bg if eff_bg is not None else (255, 255, 255)
        if _colors_nearly_equal(fg_rgb, compare_bg):
            return True, eff_bg

    return False, eff_bg


class SafeVisibleMailParser(HTMLParser):
    """O(N) HTML parser extracting ONLY human-visible text and visible anchor hrefs."""

    def __init__(self, hidden_classes: Optional[set[str]] = None, hidden_ids: Optional[set[str]] = None) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.visible_hrefs: List[str] = []
        self._tag_stack: List[Tuple[str, bool, Optional[Tuple[int, int, int]]]] = []
        self._skip_depth: int = 0
        self._hidden_classes = hidden_classes or set()
        self._hidden_ids = hidden_ids or set()
        self._pending_anchor_href: Optional[str] = None
        self._pending_anchor_has_content: bool = False

    def _current_bg(self) -> Optional[Tuple[int, int, int]]:
        if not self._tag_stack:
            return None
        return self._tag_stack[-1][2]

    def _flush_pending_anchor(self) -> None:
        if self._pending_anchor_href and self._pending_anchor_has_content:
            self.visible_hrefs.append(self._pending_anchor_href)
        self._pending_anchor_href = None
        self._pending_anchor_has_content = False

    def handle_starttag(self, tag: str, attrs: List[tuple]) -> None:
        t = (tag or "").lower()
        if t == "br":
            if self._skip_depth == 0:
                self.parts.append("\n")
            return
        if t in _HTML_VOID_TAGS:
            if t == "img" and self._skip_depth == 0 and self._pending_anchor_href:
                should_skip_img, _ = _inspect_element_visibility_and_bg(
                    t, attrs, self._current_bg(), self._hidden_classes, self._hidden_ids
                )
                if not should_skip_img:
                    self._pending_anchor_has_content = True
            return

        tag_in_skip = t in _HTML_SKIP_TAGS
        elem_hidden, eff_bg = _inspect_element_visibility_and_bg(
            t, attrs, self._current_bg(), self._hidden_classes, self._hidden_ids
        )
        should_skip = tag_in_skip or elem_hidden
        self._tag_stack.append((t, should_skip, eff_bg))
        if should_skip:
            self._skip_depth += 1
            return

        if t in _HTML_BLOCK_TAGS:
            self.parts.append("\n")

        if t == "a":
            self._flush_pending_anchor()
            for k, v in attrs:
                if (k or "").lower() == "href" and v:
                    cand = strip_invisible_chars(html.unescape(str(v))).strip()
                    if cand.lower().startswith(("http://", "https://")):
                        self._pending_anchor_href = cand
                        self._pending_anchor_has_content = False
                    break

    def handle_endtag(self, tag: str) -> None:
        t = (tag or "").lower()
        if t == "a" and self._skip_depth == 0:
            self._flush_pending_anchor()
        if t in _HTML_VOID_TAGS or not self._tag_stack:
            return
        min_idx = max(0, len(self._tag_stack) - _MAX_ENDTAG_SCAN)
        is_inline_close = (t not in _HTML_SCOPE_BARRIER_TAGS) and (t not in _HTML_SKIP_TAGS)
        for idx in range(len(self._tag_stack) - 1, min_idx - 1, -1):
            stack_tag, stack_skipped, _ = self._tag_stack[idx]
            if stack_tag == t:
                popped = self._tag_stack[idx:]
                del self._tag_stack[idx:]
                for _, was_skipped, _ in popped:
                    if was_skipped and self._skip_depth > 0:
                        self._skip_depth -= 1
                break
            if stack_tag in _HTML_SKIP_TAGS:
                break
            if is_inline_close and stack_tag in _HTML_SCOPE_BARRIER_TAGS:
                break
            if stack_skipped and stack_tag in _HTML_SCOPE_BARRIER_TAGS:
                break
        if t in _HTML_BLOCK_TAGS and self._skip_depth == 0:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            clean = strip_invisible_chars(data)
            if clean:
                self.parts.append(clean)
                if self._pending_anchor_href and clean.strip():
                    self._pending_anchor_has_content = True


def _parse_visible_html(raw_html: str) -> Tuple[str, List[str]]:
    if not raw_html:
        return "", []
    bounded = raw_html[:MAX_HTML_PARSE_CHARS] if len(raw_html) > MAX_HTML_PARSE_CHARS else raw_html
    hidden_classes, hidden_ids = _extract_stylesheet_hidden_selectors(bounded)
    parser = SafeVisibleMailParser(hidden_classes=hidden_classes, hidden_ids=hidden_ids)
    try:
        parser.feed(bounded)
        parser._flush_pending_anchor()
        parser.close()
    except Exception:
        pass
    text_val = strip_invisible_chars("".join(parser.parts))
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text_val.splitlines()]
    cleaned_text = "\n".join(line for line in lines if line)
    return cleaned_text, parser.visible_hrefs


def clean_html_to_visible_text(raw_html: Optional[str]) -> str:
    """Convert raw HTML into clean human-visible plain text, dropping hidden/cloaked elements."""
    if not raw_html:
        return ""
    cleaned_text, _ = _parse_visible_html(raw_html)
    return cleaned_text


def _normalize_plain_text(raw_text: Optional[str]) -> str:
    if not raw_text:
        return ""
    stripped = raw_text.strip()
    if stripped.startswith("<") and ("</" in stripped or "/>" in stripped):
        return clean_html_to_visible_text(stripped)
    cleaned = strip_invisible_chars(raw_text)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def _filter_and_dedupe_urls(candidates: List[str], limit: int = 20) -> List[str]:
    urls: List[str] = []
    seen: set[str] = set()
    for raw in candidates:
        u = strip_invisible_chars(html.unescape(raw or "")).strip().rstrip(".,;:!?)>\"'")
        if not u.lower().startswith(("http://", "https://")):
            continue
        low = u.lower()
        try:
            parsed = urlsplit(u)
            host = (parsed.hostname or "").lower()
            path_low = (parsed.path or "").lower()
        except Exception:
            continue
        if not host:
            continue
        if any(path_low.endswith(ext) or low.endswith(ext) for ext in _IGNORE_LINK_EXT):
            continue
        if any(h == host or host.endswith("." + h) for h in _IGNORE_LINK_HOSTS):
            continue
        if u not in seen:
            seen.add(u)
            urls.append(u)
            if len(urls) >= limit:
                return urls
    return urls[:limit]


def extract_visible_links(
    raw_html: Optional[str],
    fallback_text: Optional[str] = "",
    limit: int = 20,
) -> List[str]:
    """
    Extract actionable HTTP(S) URLs ONLY from visible DOM elements and visible text.
    Never scans raw unparsed HTML tags/hidden blocks, defeating hidden phishing-link injection.
    """
    candidates: List[str] = []
    has_html = bool(raw_html and raw_html.strip())
    if has_html:
        visible_html_text, visible_hrefs = _parse_visible_html(raw_html or "")
        candidates.extend(visible_hrefs)
        for m in _URL_IN_TEXT_RE.finditer(visible_html_text[:500_000]):
            candidates.append(m.group(0))
        if not candidates and fallback_text:
            _, mismatch = resolve_safe_mail_text(raw_html, fallback_text)
            if not mismatch:
                clean_fb = _normalize_plain_text(fallback_text)
                for m in _URL_IN_TEXT_RE.finditer(clean_fb[:500_000]):
                    candidates.append(m.group(0))
    elif fallback_text:
        clean_fb = _normalize_plain_text(fallback_text)
        for m in _URL_IN_TEXT_RE.finditer(clean_fb[:500_000]):
            candidates.append(m.group(0))

    return _filter_and_dedupe_urls(candidates, limit=limit)


def format_link_items(urls: List[str], max_items: int = 15, max_url_chars: int = 600) -> List[Dict[str, Any]]:
    """Format URLs with explicit host metadata and bounded length for LLM context safety."""
    items: List[Dict[str, Any]] = []
    for u in (urls or [])[:max_items]:
        try:
            host = (urlsplit(u).hostname or "").lower()
        except Exception:
            host = ""
        truncated = len(u) > max_url_chars
        items.append({
            "host": host,
            "url": u[:max_url_chars] if truncated else u,
            **({"truncated": True} if truncated else {}),
        })
    return items


def _tokenize_for_mime_compare(text: str) -> List[str]:
    no_urls = _URL_IN_TEXT_RE.sub(" ", text[:50_000].lower())
    return _WORD_TOKEN_RE.findall(no_urls)


def resolve_safe_mail_text(
    body_html: Optional[str],
    body_text: Optional[str],
) -> Tuple[str, bool]:
    """
    Resolve `(safe_visible_text, mime_body_mismatch)`.
    Prefers HTML-derived human-visible text when HTML is present so `text/plain` MIME-cloaking
    cannot smuggle invisible instructions past human review.
    """
    has_html = bool(body_html and body_html.strip())
    has_plain = bool(body_text and body_text.strip())

    clean_html = clean_html_to_visible_text(body_html) if has_html else ""
    clean_plain = _normalize_plain_text(body_text) if has_plain else ""

    if has_html and has_plain:
        if not clean_html and clean_plain:
            return "", True
        html_tokens = _tokenize_for_mime_compare(clean_html)
        plain_tokens = _tokenize_for_mime_compare(clean_plain)
        mismatch = False
        if plain_tokens:
            html_set = set(html_tokens)
            plain_only = [t for t in plain_tokens if t not in html_set]
            extra_ratio = len(plain_only) / max(1, len(plain_tokens))
            if len(plain_only) >= 6 and extra_ratio >= 0.30:
                mismatch = True
            elif max(len(clean_html), len(clean_plain)) >= 40:
                ratio = SequenceMatcher(None, " ".join(html_tokens[:400]), " ".join(plain_tokens[:400])).ratio()
                if ratio < 0.50:
                    mismatch = True
        return clean_html, mismatch

    if has_html:
        return clean_html, False

    return clean_plain, False


def slice_and_wrap_untrusted(
    text: Optional[str],
    label: str = "EMAIL_BODY",
    max_chars: int = 4000,
    offset: int = 0,
) -> Dict[str, Any]:
    """
    Slice untrusted text by `(offset, max_chars)` and wrap inside a random per-call boundary
    so prompt-injection payloads cannot forge a closing delimiter.
    """
    safe_text = strip_invisible_chars(text or "")
    total_chars = len(safe_text)
    safe_offset = max(0, int(offset or 0))
    safe_max = max(1, int(max_chars or 4000))
    chunk = safe_text[safe_offset : safe_offset + safe_max]
    returned_chars = len(chunk)
    end_pos = safe_offset + returned_chars
    truncated = end_pos < total_chars
    next_offset = end_pos if truncated else None

    clean_label = re.sub(r"[^A-Z0-9_]", "_", (label or "EMAIL_BODY").upper())
    nonce = secrets.token_hex(6)
    while nonce in chunk:
        nonce = secrets.token_hex(6)

    wrapped = (
        f"<<<UNTRUSTED_{clean_label}_{nonce}>>>\n"
        f"{chunk}\n"
        f"<<<END_UNTRUSTED_{clean_label}_{nonce}>>>"
    )
    return {
        "text": wrapped,
        "offset": safe_offset,
        "returned_chars": returned_chars,
        "total_chars": total_chars,
        "truncated": truncated,
        "next_offset": next_offset,
    }
