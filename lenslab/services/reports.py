from __future__ import annotations

import base64
import csv
import html
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw

from lenslab.analysis.pipeline import diagnostic_overlay
from lenslab.core.files import atomic_output, atomic_write
from lenslab.core.image_loader import load_image
from lenslab.core.metadata import human_value
from lenslab.services.export import _font

LIMITATIONS = ("Measurements describe the displayed 8-bit rendering and its analysis dimensions. "
               "Sharpness depends on scene detail, resolution, noise and processing. Noise is a flat-patch estimate; "
               "unavailable means insufficient evidence. Tonal spread is not sensor dynamic range. "
               "The technical score is an adjustable review heuristic, not artistic quality. "
               "Comparisons require controlled or corresponding subjects and consistent dimensions.")


def flatten_analysis(analysis: dict) -> dict:
    values = {"representation": analysis.get("representation"), "version": analysis["version"], "analysis_size": analysis["analysis_size"]}
    for section in ("exposure", "sharpness", "noise", "quality"):
        for key, value in analysis[section].items():
            if isinstance(value, (str, int, float, type(None))):
                values[f"{section}.{key}"] = value
    return values


def export_analysis(analyses: list[dict], target: Path) -> Path:
    if target.suffix.lower() not in (".json", ".csv"):
        raise ValueError("Numerical analysis output must be JSON or CSV.")
    if target.suffix.lower() == ".json":
        return atomic_write(target, json.dumps(analyses, indent=2, allow_nan=False).encode())
    rows = [flatten_analysis(a) for a in analyses]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, sorted({key for row in rows for key in row}))
    writer.writeheader()
    writer.writerows(rows)
    return atomic_write(target, stream.getvalue().encode())


def _png_data(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def histogram_image(analysis: dict, width: int = 720, height: int = 180) -> Image.Image:
    canvas = Image.new("RGB", (width, height), "#181d24")
    draw = ImageDraw.Draw(canvas)
    histograms = analysis["exposure"]["histogram"]
    maximum = max(max(histograms[name]) for name in ("red", "green", "blue")) or 1
    for name, color in (("red", "#fa7084"), ("green", "#76d5a3"), ("blue", "#71aaff")):
        points = [(round(i * (width - 1) / 255), height - 8 - round(v / maximum * (height - 16))) for i, v in enumerate(histograms[name])]
        draw.line(points, fill=color, width=2)
    return canvas


def report_html(source: Path, analysis: dict, notes: str = "") -> str:
    image = Image.fromarray(load_image(source, 900, raw_preview=False).rgb)
    rows = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(human_value(k, v))}</td></tr>" for k, v in flatten_analysis(analysis).items())
    metadata = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(human_value(k, v))}</td></tr>" for k, v in analysis.get("metadata", {}).items() if k not in ("exif", "path", "gps"))
    palette = " ".join(f'<span style="display:inline-block;padding:14px;border:1px solid #888;background:{color["hex"]};color:{"white" if sum(color["rgb"]) < 380 else "black"}">{color["hex"]}</span>' for color in analysis["color"]["palette"])
    overlay = Image.fromarray(diagnostic_overlay(load_image(source, 900).rgb, "Sharpness map", analysis))
    return f'''<!doctype html><html><head><meta charset="utf-8"><title>LensLab analysis · {html.escape(source.name)}</title>
<style>body{{font:15px system-ui,sans-serif;color:#202733;max-width:960px;margin:40px auto;padding:0 20px}}h1{{font-size:30px}}h2{{margin-top:30px}}img{{max-width:100%;height:auto}}table{{border-collapse:collapse;width:100%}}td,th{{padding:7px;border-bottom:1px solid #ddd;text-align:left}}th{{width:42%;font-weight:500}}.muted{{color:#596778;line-height:1.6}}</style></head><body>
<p class="muted">LENSLAB / LOCAL PHOTOGRAPHIC MEASUREMENTS</p><h1>{html.escape(source.name)}</h1>
<p>{html.escape(analysis.get("representation", "Display-referred analysis"))}</p><img src="data:image/png;base64,{_png_data(image)}">
<h2>RGB histogram</h2><img src="data:image/png;base64,{_png_data(histogram_image(analysis))}">
<h2>Measurements</h2><table>{rows}</table><h2>Color palette</h2>{palette}
<h2>Regional detail map</h2><img src="data:image/png;base64,{_png_data(overlay)}">
<h2>Metadata</h2><p class="muted">GPS and local source paths are omitted from this report.</p><table>{metadata}</table>
<h2>Private notes</h2><p>{html.escape(notes)}</p><h2>Interpretation and limitations</h2><p class="muted">{LIMITATIONS}</p>
<p>{html.escape(' '.join(analysis["quality"]["issues"]))}</p></body></html>'''


def export_report(source: Path, analysis: dict, target: Path, notes: str = "") -> Path:
    if target.suffix.lower() == ".html":
        return atomic_write(target, report_html(source, analysis, notes).encode(), overwrite=False)
    if target.suffix.lower() != ".pdf":
        raise ValueError("Choose HTML or PDF for a report.")
    # Pillow PDF pages are rendered locally with real measurements; no browser dependency.
    import textwrap
    page = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(page)
    draw.text((70, 60), "LensLab / Image analysis", font=_font(32), fill="#24354b")
    draw.text((70, 115), source.name[:70], font=_font(24), fill="#24354b")
    image = Image.fromarray(load_image(source, 900).rgb)
    image.thumbnail((1100, 540))
    page.paste(image, ((1240 - image.width) // 2, 170))
    page.paste(histogram_image(analysis, 1100, 180), (70, 740))
    lines = [f"{key}: {human_value(key, value)}" for key, value in flatten_analysis(analysis).items()]
    lines += ["", "NOTES: " + notes, "", "LIMITATIONS: " + LIMITATIONS]
    wrapped = [part for line in lines for part in (textwrap.wrap(line, width=100) or [""])]
    pages = [page]
    y = 960
    for line in wrapped:
        if y > 1650:
            page = Image.new("RGB", (1240, 1754), "white")
            pages.append(page)
            draw, y = ImageDraw.Draw(page), 80
        draw.text((70, y), line, font=_font(18), fill="#273445")
        y += 27
    return atomic_output(target, lambda p: pages[0].save(p, "PDF", save_all=True, append_images=pages[1:], resolution=150), overwrite=False)
