import base64
import xml.etree.ElementTree as ET

import pytest

from jobskill.dashboard import charts as ch

NS = "{http://www.w3.org/2000/svg}"


def parse(svg):
    return ET.fromstring(svg)


def rects(root):
    return [e for e in root.iter(NS + "rect")]


def texts(root):
    return [e.text for e in root.iter(NS + "text")]


def test_text_width_orders_narrow_normal_and_wide_strings():
    assert ch.text_width("iii") < ch.text_width("abc") < ch.text_width("MMM")
    assert ch.truncate("short", 12, 200) == "short"
    cut = ch.truncate("a very long skill label that cannot possibly fit", 12, 120)
    assert cut.endswith("...") and ch.text_width(cut, 12) <= 140


def test_nice_ticks_are_round_start_at_zero_and_cover_the_maximum():
    for vmax in (0.93, 7.3, 21.8, 36.7, 100, 0.05):
        ticks = ch.nice_ticks(vmax)
        assert ticks[0] == 0 and ticks[-1] >= vmax and len(ticks) >= 3
        steps = {round(b - a, 9) for a, b in zip(ticks, ticks[1:], strict=False)}
        assert len(steps) == 1
    assert ch.nice_ticks(0) == [0.0, 1.0]


def test_hbar_chart_is_valid_svg_with_proportional_bars_whiskers_and_escaped_labels():
    rows = [{"label": "c++ & <tools>", "value": 20.0, "lo": 15.0, "hi": 25.0, "note": "have 0.5", "color": ch.ORANGE},
            {"label": "aws", "value": 10.0, "color": ch.BLUE}]
    svg = ch.hbar_chart(rows, "Title <&>", "sub", xlabel="axis", legend=[("a", ch.BLUE), ("b", ch.ORANGE)])
    root = parse(svg)                                                           # parses: escaping is correct
    assert root.get("role") == "img" and "Title <&>" in root.find(NS + "title").text
    bars = [r for r in rects(root) if r.get("fill") in (ch.ORANGE, ch.BLUE) and float(r.get("width")) > 20]
    assert len(bars) == 2 and bars[0].get("fill") == ch.ORANGE
    assert float(bars[0].get("width")) == pytest.approx(2 * float(bars[1].get("width")), rel=0.01)   # 20 vs 10
    assert any("95% CI 15.0 to 25.0" in (b.find(NS + "title").text if b.find(NS + "title") is not None else "") for b in bars)
    t = texts(root)
    assert "c++ & <tools>" in t and "20.0   have 0.5" in t and "10.0" in t and "axis" in t
    assert sum(1 for _ in root.iter(NS + "line")) > 6                           # grid, axis and the whisker strokes
    assert 'width="820"' in svg


def test_hbar_chart_scales_height_with_rows_truncates_long_labels_and_handles_empty():
    many = [{"label": f"skill {i}", "value": float(i + 1)} for i in range(15)]
    h15 = float(parse(ch.hbar_chart(many, "t")).get("height"))
    h5 = float(parse(ch.hbar_chart(many[:5], "t")).get("height"))
    assert h15 > h5 and h15 - h5 == pytest.approx(10 * 26)
    long_label = [{"label": "x" * 200, "value": 1.0}]
    assert any(s.endswith("...") for s in texts(parse(ch.hbar_chart(long_label, "t"))))
    empty = parse(ch.hbar_chart([], "Nothing"))
    assert "No data yet" in texts(empty)


def test_grouped_bars_have_one_bar_per_group_and_series_and_skip_missing_values():
    series = [{"name": "P", "color": ch.BLUE, "values": [0.5, 1.0], "lo": [0.4, 0.9], "hi": [0.6, 1.0]},
              {"name": "R", "color": ch.ORANGE, "values": [0.25, None]}]
    root = parse(ch.grouped_bar_chart(["E0", "E2"], series, "t", "s"))
    blue = [r for r in rects(root) if r.get("fill") == ch.BLUE and float(r.get("height")) > 20]
    orange = [r for r in rects(root) if r.get("fill") == ch.ORANGE and float(r.get("height")) > 20]
    assert len(blue) == 2 and len(orange) == 1                                  # the None value draws no bar
    assert float(blue[1].get("height")) == pytest.approx(2 * float(blue[0].get("height")), rel=0.01)
    assert float(blue[0].get("height")) == pytest.approx(2 * float(orange[0].get("height")), rel=0.01)
    t = texts(root)
    assert {"E0", "E2", "P", "R", "0.50", "1.00", "0.25"} <= set(t) and "1.0" in t        # consistent tick format


def test_stacked_bar_segments_are_proportional_and_labelled_with_counts_and_shares():
    parts = [("big", 24, ch.BLUE), ("mid", 3, ch.SKY), ("tiny", 1, ch.RED)]
    root = parse(ch.stacked_bar(parts, "t", "s", note="a note"))
    segs = [r for r in rects(root) if r.get("fill") in (ch.BLUE, ch.SKY, ch.RED) and float(r.get("height")) > 30]
    assert [round(float(r.get("width")) / sum(float(x.get("width")) for x in segs), 3) for r in segs] == [0.857, 0.107, 0.036]
    t = texts(root)
    assert "big: 24 (86%)" in t and "tiny: 1 (4%)" in t and "a note" in t and "86%" in t
    assert "No data yet" in texts(parse(ch.stacked_bar([("x", 0, ch.BLUE)], "t")))


def test_heatmap_cells_labels_and_relative_intensity():
    root = parse(ch.heatmap(["aws", "c++"], ["A", "B", "C"], [[10.0, None, 20.0], [0.0, 5.0, 40.0]], "Very long heatmap title for width"))
    cells = [r for r in rects(root) if r.find(NS + "title") is not None]
    assert len(cells) == 5                                                       # the None cell has no tooltip
    t = texts(root)
    assert {"aws", "c++", "A", "B", "C", "10", "20", "40"} <= set(t)
    fills = {r.find(NS + "title").text: r.get("fill") for r in cells}
    assert fills["c++ / C: 40"] == "#0072b2" and fills["aws / A: 10"] > fills["c++ / C: 40"]    # darker = larger = lower hex
    assert float(root.get("width")) >= ch.text_width("Very long heatmap title for width", 16)


def test_data_uri_round_trips():
    svg = ch.hbar_chart([{"label": "a", "value": 1.0}], "t")
    uri = ch.svg_data_uri(svg)
    assert uri.startswith("data:image/svg+xml;base64,")
    assert base64.b64decode(uri.split(",", 1)[1]).decode("utf-8") == svg
