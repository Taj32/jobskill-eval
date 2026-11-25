"""HTML -> readable plain text, keeping list/heading structure (S3 quotes must match this text)."""
from __future__ import annotations

import html
import re
import warnings

from bs4 import BeautifulSoup, FeatureNotFound, MarkupResemblesLocatorWarning

_BLOCK = ("p", "div", "section", "article", "header", "footer", "table", "tr", "ul", "ol",
          "blockquote", "pre")
_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\ufeff]")


def _soup(raw: str) -> BeautifulSoup:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", MarkupResemblesLocatorWarning)
        try:
            return BeautifulSoup(raw, "lxml")
        except FeatureNotFound:
            return BeautifulSoup(raw, "html.parser")


def normalize_whitespace(text: str) -> str:
    text = _ZERO_WIDTH.sub("", text.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n"))
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def html_to_text(raw: str | None, is_html: bool = True) -> str:
    """Convert a posting description to plain text.

    Inline tags are joined (no stray line breaks inside a sentence); block tags, <br> and <li>
    become line breaks / '- ' bullets. Plain-text input is only whitespace-normalized.
    """
    if not raw:
        return ""
    if not (is_html and "<" in raw):
        return normalize_whitespace(html.unescape(raw) if "&" in raw else raw)
    soup = _soup(raw)
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for li in soup.find_all("li"):
        li.insert_before("\n- ")  # no trailing newline: consecutive bullets stay adjacent
    for tag in soup.find_all(list(_BLOCK)):
        tag.insert_before("\n")
        tag.insert_after("\n")
    for tag in soup.find_all(list(_HEADINGS)):
        tag.insert_before("\n\n")
        tag.insert_after("\n")
    return normalize_whitespace(html.unescape(soup.get_text()))
