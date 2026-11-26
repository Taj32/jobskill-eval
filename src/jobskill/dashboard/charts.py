"""Dependency-free SVG charts for the README, the plain-English summary and the dashboard.

Charts are built from a tiny drawing layer (rect / line / text / circle) that renders to SVG. Nothing here needs matplotlib
or a browser, so the same code runs in CI, in the Streamlit app and on a Hugging Face Space. Colours are the Okabe-Ito
colour-blind-safe palette. Text widths are estimated (SVG cannot measure them), so labels get generous room.
"""
from __future__ import annotations

import base64
import math
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

BLUE, ORANGE, GREEN, RED, PURPLE, SKY, YELLOW, GREY = ("#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9",
                                                       "#F0E442", "#8a8f98")
INK, MUTED, GRID, BG = "#1f2328", "#59636e", "#d8dee4", "#ffffff"
FONT = "Helvetica, Arial, 'DejaVu Sans', sans-serif"


def text_width(s: str, size: float = 12) -> float:
    """Rough rendered width of `s` in px (sans-serif): narrow, wide and upper-case characters are weighted."""
    w = 0.0
    for ch in s:
        if ch in "iljtf.,:;|'!()[]/ ":
            w += 0.32
        elif ch in "mwMW@%":
            w += 0.86
        elif ch.isupper():
            w += 0.66
        elif ch.isdigit():
            w += 0.58
        else:
            w += 0.55
    return w * size


def truncate(s: str, size: float, max_px: float) -> str:
    if text_width(s, size) <= max_px:
        return s
    while s and text_width(s + "...", size) > max_px:
        s = s[:-1]
    return s.rstrip() + "..."


def nice_ticks(vmax: float, n: int = 5) -> list[float]:
    """Round tick positions from 0 to just above `vmax` (steps of 1, 2 or 5 times a power of ten)."""
    if vmax <= 0:
        return [0.0, 1.0]
    raw = vmax / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    ticks, v = [], 0.0
    while v < vmax + step * 0.999:
        ticks.append(round(v, 10))
        v += step
    return ticks


@dataclass
class Canvas:
    width: float
    height: float
    title: str = ""
    desc: str = ""
    items: list[tuple] = field(default_factory=list)

    def rect(self, x, y, w, h, fill, stroke=None, rx=0.0, tip=None):
        self.items.append(("rect", x, y, w, h, fill, stroke, rx, tip))

    def line(self, x1, y1, x2, y2, stroke=INK, width=1.0, dash=None):
        self.items.append(("line", x1, y1, x2, y2, stroke, width, dash))

    def text(self, x, y, s, size=12, fill=INK, anchor="start", weight="normal"):
        self.items.append(("text", x, y, str(s), size, fill, anchor, weight))

    def circle(self, cx, cy, r, fill, stroke=None):
        self.items.append(("circle", cx, cy, r, fill, stroke))

    def svg(self) -> str:
        f = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")  # noqa: E731
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(self.width)}" height="{f(self.height)}" '
               f'viewBox="0 0 {f(self.width)} {f(self.height)}" role="img" font-family={quoteattr(FONT)}>']
        if self.title:
            out.append(f"<title>{escape(self.title)}</title>")
        if self.desc:
            out.append(f"<desc>{escape(self.desc)}</desc>")
        out.append(f'<rect width="{f(self.width)}" height="{f(self.height)}" fill="{BG}"/>')
        for it in self.items:
            kind = it[0]
            if kind == "rect":
                _, x, y, w, h, fill, stroke, rx, tip = it
                attrs = f'x="{f(x)}" y="{f(y)}" width="{f(max(w, 0))}" height="{f(max(h, 0))}" fill="{fill}"'
                if stroke:
                    attrs += f' stroke="{stroke}"'
                if rx:
                    attrs += f' rx="{f(rx)}"'
                out.append(f"<rect {attrs}>" + (f"<title>{escape(tip)}</title></rect>" if tip else "</rect>"))
            elif kind == "line":
                _, x1, y1, x2, y2, stroke, width, dash = it
                d = f' stroke-dasharray="{dash}"' if dash else ""
                out.append(f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}" stroke="{stroke}" '
                           f'stroke-width="{f(width)}"{d}/>')
            elif kind == "circle":
                _, cx, cy, r, fill, stroke = it
                s = f' stroke="{stroke}"' if stroke else ""
                out.append(f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="{fill}"{s}/>')
            else:
                _, x, y, s, size, fill, anchor, weight = it
                w = f' font-weight="{weight}"' if weight != "normal" else ""
                out.append(f'<text x="{f(x)}" y="{f(y)}" font-size="{f(size)}" fill="{fill}" text-anchor="{anchor}"{w}>'
                           f"{escape(s)}</text>")
        out.append("</svg>")
        return "\n".join(out)


def svg_data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def fit_width(width: float, title: str, subtitle: str | None) -> float:
    """Widen the canvas if the title or subtitle (estimated width plus 8% slack) would not fit."""
    need = max(text_width(title, 16) * 1.08, text_width(subtitle or "", 12) * 1.08) + 40
    return max(width, need)


def _header(c: Canvas, title: str, subtitle: str | None, x: float = 16) -> None:
    c.text(x, 26, title, 16, INK, weight="bold")
    if subtitle:
        c.text(x, 46, subtitle, 12, MUTED)


def empty_chart(title: str, message: str = "No data yet", width: float = 640, height: float = 120) -> str:
    c = Canvas(width, height, title, message)
    _header(c, title, None)
    c.text(16, 70, message, 13, MUTED)
    return c.svg()


# ------------------------------------------------------------------ horizontal bars with optional 95% whiskers
def hbar_chart(rows: list[dict], title: str, subtitle: str | None = None, xlabel: str = "", width: float = 820,
               fmt: str = "{:.1f}", legend: list[tuple[str, str]] | None = None, label_px: float = 260) -> str:
    """rows: {label, value, lo=None, hi=None, color=BLUE, note=''}. Bars start at 0; lo/hi draw a whisker."""
    if not rows:
        return empty_chart(title)
    row_h, top, bottom = 26.0, 70.0, 46.0
    labels = [truncate(r["label"], 12, label_px) for r in rows]
    left = min(max(text_width(s, 12) for s in labels) * 1.12 + 28, label_px * 1.12 + 28)
    right = max(120.0, max(text_width(fmt.format(r["value"]) + (f"   {r['note']}" if r.get("note") else ""), 11) * 1.12 for r in rows) + 24)
    width = fit_width(max(width, left + right + 360), title, subtitle)
    vmax = max([r.get("hi") if r.get("hi") is not None else r["value"] for r in rows] + [1e-9])
    ticks = nice_ticks(vmax)
    xmax = ticks[-1]
    plot_w = width - left - right
    height = top + row_h * len(rows) + bottom
    c = Canvas(width, height, title, subtitle or "")
    _header(c, title, subtitle)
    sx = lambda v: left + plot_w * v / xmax  # noqa: E731
    for t in ticks:
        c.line(sx(t), top - 6, sx(t), top + row_h * len(rows), GRID)
        c.text(sx(t), top + row_h * len(rows) + 16, f"{t:g}", 11, MUTED, "middle")
    if xlabel:
        c.text(left + plot_w / 2, height - 8, xlabel, 12, MUTED, "middle")
    for i, (r, label) in enumerate(zip(rows, labels, strict=True)):
        y = top + i * row_h
        mid = y + row_h / 2
        color = r.get("color", BLUE)
        c.text(left - 10, mid + 4, label, 12, INK, "end")
        tip = f"{r['label']}: {fmt.format(r['value'])}" + (
            f" (95% CI {fmt.format(r['lo'])} to {fmt.format(r['hi'])})" if r.get("lo") is not None else "")
        c.rect(left, y + 4, max(sx(r["value"]) - left, 0.5), row_h - 8, color, rx=2, tip=tip)
        end = sx(r["value"])
        if r.get("lo") is not None and r.get("hi") is not None:
            c.line(sx(r["lo"]), mid, sx(r["hi"]), mid, INK, 1.4)
            c.line(sx(r["lo"]), mid - 4, sx(r["lo"]), mid + 4, INK, 1.4)
            c.line(sx(r["hi"]), mid - 4, sx(r["hi"]), mid + 4, INK, 1.4)
            end = max(end, sx(r["hi"]))
        c.text(end + 8, mid + 4, fmt.format(r["value"]) + (f"   {r['note']}" if r.get("note") else ""), 11, MUTED)
    c.line(left, top - 6, left, top + row_h * len(rows), INK, 1)
    if legend:
        x = width - 16
        for name, col in reversed(legend):
            x -= text_width(name, 11) * 1.12 + 34
            c.rect(x, 54, 12, 12, col, rx=2)
            c.text(x + 18, 64, name, 11, MUTED)
    return c.svg()


# ------------------------------------------------------------------ grouped vertical bars (0..1 scores)
def grouped_bar_chart(groups: list[str], series: list[dict], title: str, subtitle: str | None = None, width: float = 780,
                      height: float = 400, fmt: str = "{:.2f}", ymax: float = 1.0) -> str:
    """series: {name, color, values:[...], lo:[...]|None, hi:[...]|None} with one value per group."""
    if not groups or not series:
        return empty_chart(title)
    left, right, top, bottom = 56.0, 24.0, 84.0, 52.0
    width = fit_width(width, title, subtitle)
    c = Canvas(width, height, title, subtitle or "")
    _header(c, title, subtitle)
    plot_w, plot_h = width - left - right, height - top - bottom
    sy = lambda v: top + plot_h * (1 - v / ymax)  # noqa: E731
    for t in nice_ticks(ymax, 5):
        if t > ymax + 1e-9:
            continue
        c.line(left, sy(t), left + plot_w, sy(t), GRID)
        c.text(left - 8, sy(t) + 4, f"{t:.1f}" if ymax <= 1.0 else f"{t:g}", 11, MUTED, "end")
    gw = plot_w / len(groups)
    bw = min(gw * 0.78 / len(series), 52)
    x = width - 16
    for s in reversed(series):
        x -= text_width(s["name"], 11) * 1.12 + 34
        c.rect(x, 54, 12, 12, s["color"], rx=2)
        c.text(x + 18, 64, s["name"], 11, MUTED)
    for gi, g in enumerate(groups):
        gx = left + gi * gw + gw / 2
        c.text(gx, height - bottom + 20, g, 12, INK, "middle", "bold")
        start = gx - bw * len(series) / 2
        for si, s in enumerate(series):
            v = s["values"][gi]
            if v is None:
                continue
            bx = start + si * bw
            c.rect(bx + 2, sy(v), bw - 4, top + plot_h - sy(v), s["color"], rx=2,
                   tip=f"{g} / {s['name']}: {fmt.format(v)}")
            mid = bx + bw / 2
            lo, hi = (s.get("lo") or [None] * len(groups))[gi], (s.get("hi") or [None] * len(groups))[gi]
            if lo is not None and hi is not None:
                c.line(mid, sy(lo), mid, sy(hi), INK, 1.4)
                c.line(mid - 4, sy(lo), mid + 4, sy(lo), INK, 1.4)
                c.line(mid - 4, sy(hi), mid + 4, sy(hi), INK, 1.4)
            top_y = sy(hi if hi is not None else v)
            c.text(mid, top_y - 6, fmt.format(v), 11, MUTED, "middle")
    c.line(left, top + plot_h, left + plot_w, top + plot_h, INK, 1)
    return c.svg()


# ------------------------------------------------------------------ one stacked bar (shares of a whole)
def stacked_bar(parts: list[tuple[str, float, str]], title: str, subtitle: str | None = None, width: float = 780,
                note: str | None = None) -> str:
    """parts: (label, value, colour). Segment widths are proportional to the values."""
    total = sum(v for _, v, _ in parts)
    if not parts or total <= 0:
        return empty_chart(title)
    left, right, y, h = 16.0, 16.0, 70.0, 38.0
    width = fit_width(width, title, subtitle)
    plot_w = width - left - right
    rows = (len(parts) + 1) // 2
    height = y + h + 34 + rows * 24 + (26 if note else 0) + 12
    c = Canvas(width, height, title, subtitle or "")
    _header(c, title, subtitle)
    x = left
    for label, v, col in parts:
        w = plot_w * v / total
        if v > 0:
            c.rect(x, y, w, h, col, tip=f"{label}: {v:g} ({v / total:.0%})")
            if w > 44:
                c.text(x + w / 2, y + h / 2 + 5, f"{v / total:.0%}", 13, "#ffffff", "middle", "bold")
        x += w
    for i, (label, v, col) in enumerate(parts):
        lx = left + (i % 2) * (plot_w / 2)
        ly = y + h + 36 + (i // 2) * 24
        c.rect(lx, ly - 11, 13, 13, col, rx=2)
        c.text(lx + 20, ly, f"{label}: {v:g} ({v / total:.0%})", 12, INK)
    if note:
        c.text(left, height - 12, note, 11, MUTED)
    return c.svg()


# ------------------------------------------------------------------ heatmap
def _blend(t: float, lo=(255, 255, 255), hi=(0, 114, 178)) -> str:
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(lo, hi, strict=True))


def heatmap(row_labels: list[str], col_labels: list[str], matrix: list[list[float | None]], title: str,
            subtitle: str | None = None, fmt: str = "{:.0f}", cell_w: float = 92, cell_h: float = 26) -> str:
    """matrix[r][c]; None draws an empty cell. Colour intensity is relative to the largest value."""
    if not row_labels or not col_labels:
        return empty_chart(title)
    vmax = max([v for row in matrix for v in row if v is not None] + [1e-9])
    left = max(text_width(s, 12) for s in row_labels) + 24
    top = 78.0
    width = max(left + cell_w * len(col_labels) + 24, text_width(title, 16) * 1.1 + 40, text_width(subtitle or "", 12) * 1.1 + 40)
    height = top + cell_h * len(row_labels) + 24
    c = Canvas(width, height, title, subtitle or "")
    _header(c, title, subtitle)
    for ci, col in enumerate(col_labels):
        c.text(left + ci * cell_w + cell_w / 2, top - 10, col, 12, INK, "middle", "bold")
    for ri, rl in enumerate(row_labels):
        y = top + ri * cell_h
        c.text(left - 10, y + cell_h / 2 + 4, rl, 12, INK, "end")
        for ci in range(len(col_labels)):
            v = matrix[ri][ci]
            x = left + ci * cell_w
            if v is None:
                c.rect(x + 1, y + 1, cell_w - 2, cell_h - 2, "#f6f8fa")
                continue
            t = v / vmax
            c.rect(x + 1, y + 1, cell_w - 2, cell_h - 2, _blend(t), tip=f"{rl} / {col_labels[ci]}: {fmt.format(v)}")
            c.text(x + cell_w / 2, y + cell_h / 2 + 4, fmt.format(v), 11, "#ffffff" if t > 0.55 else INK, "middle")
    return c.svg()
