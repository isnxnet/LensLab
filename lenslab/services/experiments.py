"""Reproducible, immutable measurement snapshots with separately editable notes."""
from collections import defaultdict
import csv
from datetime import datetime, timezone
from html import escape
import io
import json
from pathlib import Path

import cv2
import numpy as np
import rawpy

from lenslab import __version__
from lenslab.analysis.optics import calibrate, field_map, luminance, slanted_edge
from lenslab.analysis.sensor import characterize
from lenslab.core.files import atomic_write
from lenslab.core.metadata import extract_metadata
from lenslab.core.raw_decoder import RAW_EXTENSIONS
from lenslab.library.scanner import file_hash
from lenslab.services.imaging import linear_rgb


VARIABLES = {"Aperture (f-number)": "aperture", "ISO": "iso", "Shutter (s)": "shutter",
             "Focal length (mm)": "focal_length", "Exposure bias (EV)": "exposure_bias", "Manual": "manual"}
RESPONSES = ["Mean luminance", "Spatial SD", "Gradient energy", "MTF50 (cy/px)",
             "R−G (px)", "B−G (px)", "Mean corner loss (EV)", "Corners / center (%)"]
OPTICS = ["Slanted edge + lateral CA", "Sharpness field", "Vignetting", "Checkerboard"]


def metadata(path):
    meta = extract_metadata(Path(path))
    if Path(path).suffix.lower() in RAW_EXTENSIONS:
        with rawpy.imread(str(path)) as raw:
            for name, attr in (("iso", "iso_speed"), ("shutter", "shutter"), ("aperture", "aperture"),
                               ("focal_length", "focal_length")):
                value = getattr(raw.other, attr, None)
                if value and value > 0:
                    meta.setdefault(name, float(f"{value:.6g}"))
    return meta


def summarize(rows, x_label, y_label, model):
    groups = defaultdict(list)
    for row in rows:
        if not np.isfinite([row["x"], row["y"]]).all():
            raise ValueError("Measurements must be finite.")
        groups[row["x"]].append(row)
    stats, outliers = [], []
    for x, group in sorted(groups.items()):
        a = np.array([r["y"] for r in group], dtype=float)
        n = len(a)
        med = np.median(a)
        mad = np.median(abs(a-med))
        for r in group:
            r["outlier"] = bool(n >= 4 and abs(r["y"]-med) > max(3.5*1.4826*mad, 1e-12))
            if r["outlier"]:
                outliers.append((x, r["y"]))
        sd = np.std(a, ddof=1) if n > 1 else None
        stats.append(dict(x=x, n=n, mean=a.mean(), sd=sd, sem=sd/np.sqrt(n) if sd is not None else None))
    curve = dict(title="Group means ± SEM", x=x_label, y=y_label, points=[(s["x"], s["mean"]) for s in stats],
                 errors=[s["sem"] for s in stats], samples=[(r["x"], r["y"]) for r in rows], outliers=outliers)
    metrics = {"Observations": len(rows), "Levels": len(stats), "Flagged · retained": len(outliers)}
    warnings = []
    degree = {"None": 0, "Linear": 1, "Quadratic": 2}[model]
    if degree and len(stats) > degree:
        x, y = np.asarray(curve["points"], float).T
        fit = np.polynomial.Polynomial.fit(x, y, degree)
        domain = np.linspace(x.min(), x.max(), 120)
        curve["fit"] = list(zip(domain, fit(domain)))
        metrics.update({f"Coefficient x^{k}": v for k, v in enumerate(fit.convert().coef)})
        metrics["R²"] = 1 - np.sum((fit(x)-y)**2)/np.sum((y-y.mean())**2) if np.ptp(y) else None
        if len(stats) == degree + 1:
            warnings.append("Exact interpolation. No degrees of freedom to assess residuals.")
    elif degree:
        warnings.append("Insufficient distinct levels for requested fit.")
    return dict(metrics=metrics, curves=[curve], rows=rows, groups=stats, warnings=warnings)


def response(rgb, name):
    if name in RESPONSES[3:6]:
        value = slanted_edge(rgb)["metrics"][name]
        if value is None:
            raise ValueError(f"{name} unavailable. Check the edge, channel contrast or Nyquist limit.")
        return value
    if name in RESPONSES[6:]:
        return field_map(rgb, name == RESPONSES[6])["metrics"][name]
    y = luminance(rgb)
    if name == RESPONSES[0]:
        return y.mean(dtype=float)
    if name == RESPONSES[1]:
        return y.std(dtype=float)
    return sum((cv2.Sobel(y, cv2.CV_32F, dx, 1-dx)**2).mean(dtype=float) for dx in (0, 1))


def measure(kind, inputs, settings, ctx):
    if not inputs:
        raise ValueError("Add input files first.")
    records, files, stamps = [], [], []
    for i, item in enumerate(inputs):
        path = Path(item["path"])
        ctx.progress(i, len(inputs), f"Checking {path.name}")
        stat = path.stat()
        stamps.append((stat.st_size, stat.st_mtime_ns))
        m = metadata(path)
        digest = file_hash(path, ctx)
        if item.get("sha256") and digest != item["sha256"]:
            raise ValueError(f"Source changed since import or measurement: {path.name}. Refresh and select it again.")
        record = dict(item, name=path.name, sha256=digest, exif={k:m[k] for k in
            ("camera", "lens", "iso", "shutter", "aperture", "focal_length", "exposure_bias") if k in m})
        if kind == "Sensor" and not record.get("seconds"):
            record["seconds"] = m.get("shutter") or 0
        files.append(path)
        records.append(record)
    if kind == "Sensor":
        if len({r["sha256"] for r in records}) != len(records):
            raise ValueError("Identical files detected. Use independent captures for temporal measurements.")
        for key in ("camera", "iso"):
            if len({r["exif"][key] for r in records if key in r["exif"]}) > 1:
                raise ValueError(f"Use one {key} for sensor measurements.")
        result = characterize(records, settings["channel"], settings["black"], settings["white"], ctx)
        if any(not r["exif"].get("iso") for r in records):
            result["warnings"].append("ISO missing on some frames. Verify consistent gain manually.")
    else:
        def images():
            for i, path in enumerate(files):
                ctx.progress(i, len(files), f"Measuring {path.name}")
                rgb = linear_rgb(path, settings["linear"])
                h, w = rgb.shape[:2]
                records[i]["size"] = [w, h]
                if settings.get("roi") and settings.get("test") != OPTICS[3]:
                    x, y, u, v = np.rint(np.array(settings["roi"])*[w,h,w,h]).astype(int)
                    rgb = rgb[y:v, x:u]
                    if min(rgb.shape[:2]) < 4:
                        raise ValueError("Draw a larger region.")
                yield rgb
        if kind == "Experiments":
            key = VARIABLES[settings["x"]]
            rows = []
            for index, (record, image) in enumerate(zip(records, images())):
                value = record.get("manual") if key == "manual" else record["exif"].get(key)
                if value is None:
                    raise ValueError(f"Missing {key} on {record['name']}. Use manual levels.")
                rows.append(dict(file=record["name"], index=index+1, x=float(value), y=response(image, settings["y"])))
            result = summarize(rows, settings["x"], settings["y"], settings["fit"])
            if len({tuple(r["size"]) for r in records}) > 1:
                result["warnings"].append("Different source dimensions. Pixel-dependent responses may not be comparable.")
        elif settings["test"] == OPTICS[3]:
            result = calibrate(images(), settings["cols"], settings["rows"])
        else:
            if len(files) != 1:
                raise ValueError("Choose one frame for this measurement.")
            rgb = next(images())
            if settings["test"] == OPTICS[0]:
                result = slanted_edge(rgb, settings["pitch"], records[0]["size"][1])
            else:
                result = field_map(rgb, settings["test"] == OPTICS[2])
    for p, stamp in zip(files, stamps):
        stat = p.stat()
        if stamp != (stat.st_size, stat.st_mtime_ns):
            raise ValueError(f"{p.name} changed during measurement.")
    ctx.check()
    record = dict(kind=kind, settings=settings, inputs=records, result=result,
                  created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  versions=dict(LensLab=__version__, numpy=np.__version__, OpenCV=cv2.__version__, rawpy=rawpy.__version__))
    return json.loads(json.dumps(record, allow_nan=False, default=lambda a: a.tolist()))


def csv_text(record):
    result = record["result"]
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["section", "index", "field", "value"])
    def row(section, index, field, value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            value = "'" + value
        writer.writerow([section, index, field, value])
    for key in ("name", "notes", "created", "kind"):
        row("session", 0, key, record.get(key))
    for key, source in (("settings", record["settings"]), ("metrics", result["metrics"]),
                        ("versions", record["versions"]), ("plane", result.get("plane", {})),
                        ("calibration", result.get("calibration", {}))):
        for field, value in source.items():
            row(key, 0, field, value)
    for section, values in (("inputs", record["inputs"]), ("groups", result.get("groups", [])),
                            ("observations", result.get("rows", []))):
        for i, entry in enumerate(values, 1):
            for key, value in entry.items():
                if key != "path":
                    row(section, i, key, value)
    for curve in result.get("curves", []):
        for i, (x, y) in enumerate(curve["points"], 1):
            row(curve["title"], i, curve["x"], x)
            row(curve["title"], i, curve["y"], y)
    for i, values in enumerate(result.get("grid", [])):
        for j, value in enumerate(values):
            row(result["unit"], i, j, value)
    for i, warning in enumerate(result.get("warnings", [])):
        row("warning", i, "message", warning)
    return stream.getvalue()


def report_graph(result):
    """Inline SVG, portable to an offline browser without scripts or a CDN."""
    if "grid" in result:
        rows = "".join("<tr>" + "".join(f"<td>{v:.3g}</td>" for v in row) + "</tr>" for row in result["grid"])
        return f'<h2>{escape(result["unit"])}</h2><table>{rows}</table>'
    graphs = []
    for c in result.get("curves", []):
        if not c["points"] or c.get("scatter"):
            continue
        series = c["points"] + c.get("fit", []) + c.get("samples", [])
        x, y = np.array(series).T
        xmin, xmax, ymin, ymax = x.min(), x.max(), y.min(), y.max()
        def xp(v):
            return 90 + 610*(v-xmin)/(xmax-xmin) if xmax>xmin else 395
        def yp(v):
            return 230 - 200*(v-ymin)/(ymax-ymin) if ymax>ymin else 130
        svg = [f'<h2>{escape(c["title"])}</h2><svg viewBox="0 0 750 295" width="100%" font-size="13">',
               '<path d="M80 15 V240 H715" stroke="#789" fill="none"/>',
               f'<text x="3" y="30">{ymax:.4g}</text><text x="3" y="230">{ymin:.4g}</text>',
               f'<text x="85" y="260">{xmin:.4g}</text><text x="675" y="260">{xmax:.4g}</text>',
               f'<text x="90" y="15">{escape(c["y"])}</text><text x="330" y="280">{escape(c["x"])}</text>']
        for name, color in (("points", "#007969"), ("fit", "#c76812")):
            if c.get(name):
                points = " ".join(f"{xp(u):.2f},{yp(v):.2f}" for u,v in c[name])
                svg.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2"/>')
        for (u,v), error in zip(c["points"], c.get("errors", [None]*len(c["points"]))):
            if len(c["points"]) < 80:
                svg.append(f'<circle cx="{xp(u)}" cy="{yp(v)}" r="3" fill="#007969"/>')
            if error:
                svg.append(f'<path d="M{xp(u)} {yp(v-error)} V{yp(v+error)}" stroke="#007969"/>')
        graphs.append("".join(svg)+"</svg>")
    return "".join(graphs)


def export_record(record, path):
    path = Path(path)
    public = dict(record, inputs=[{k:v for k,v in r.items() if k != "path"} for r in record["inputs"]])
    data = json.dumps(public, ensure_ascii=False, indent=2, allow_nan=False)
    if path.suffix.lower() == ".html":
        body = "".join(f"<tr><td>{escape(k)}</td><td>{escape(str(v if v is not None else 'Unavailable'))}</td></tr>"
                       for k, v in record["result"]["metrics"].items())
        alerts = " ".join(record["result"].get("warnings", []))
        data = f"""<!doctype html><meta charset=utf-8><title>LensLab measurement</title>
        <style>body{{font:16px system-ui;margin:5% auto;width:85%;max-width:1000px;color:#234}}
        td{{border-bottom:1px solid #ccd;padding:9px 18px}} pre,p{{white-space:pre-wrap;overflow-wrap:anywhere}}
        pre{{background:#edf3f6;padding:20px;font-size:12px}}</style>
        <small>LENSLAB &nbsp; / &nbsp; {escape(record['kind'])} · {record['created']}</small>
        <h1>{escape(record['name'])}</h1><p>{escape(record['notes'])}</p><table>{body}</table>
        <p>{escape(alerts)}</p><p>Relative measurements under the recorded input assumptions.
        Uncertainty bars are sample standard errors. Flagged points remain included.
        No instrument certification. See the matching LensLab protocols for interpretation.</p>
        {report_graph(record["result"])}
        <h2>Reproduction data</h2><pre>{escape(data)}</pre>"""
    elif path.suffix.lower() == ".csv":
        data = csv_text(public)
    elif path.suffix.lower() != ".json":
        raise ValueError("Choose CSV, HTML or JSON.")
    return atomic_write(path, data.encode("utf-8"), overwrite=False)
