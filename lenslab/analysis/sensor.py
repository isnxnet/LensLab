"""Streaming, per-CFA-plane dark and flat measurements. All input values are DN."""
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
import rawpy

from lenslab.core.raw_decoder import RAW_EXTENSIONS


def bayer(raw, channel):
    values = raw.raw_image_visible
    if values.ndim != 2 or np.shape(raw.raw_pattern) != (2, 2):
        raise ValueError("A native 2 × 2 Bayer mosaic is required. Avoid sRAW, X-Trans and RGB files.")
    tile = raw.raw_colors_visible[:2, :2]
    colors = [chr(raw.color_desc[k]) for k in tile.flat]
    if sorted(colors) != list("BGGR"):
        raise ValueError("Only RGB Bayer data are supported.")
    greens = [i for i, c in enumerate(colors) if c == "G"]
    colors[greens[0]], colors[greens[1]] = "G1", "G2"
    y, x = divmod(colors.index(channel), 2)
    k = int(tile[y, x])
    black = float(raw.black_level_per_channel[k])
    whites = raw.camera_white_level_per_channel
    white = float((whites[k] if whites else None) or raw.white_level)
    return values[y::2, x::2].astype(np.float32) - black, dict(
        channel=channel, x=x, y=y, stride=2, black=black, white=white, shape=list(values.shape))


def read_plane(path, channel, black, white):
    path = Path(path)
    if channel == "Mono":
        if path.suffix.lower() not in (".png", ".tiff", ".tif"):
            raise ValueError("Mono requires a linear 16-bit single-channel TIFF or PNG.")
        values = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
        if values is None or values.ndim != 2 or values.dtype != np.uint16:
            raise ValueError("Use unpacked 16-bit monochrome DN frames.")
        return values.astype(np.float32)-black, dict(channel=channel, x=0, y=0, stride=1,
            black=black, white=white, shape=list(values.shape))
    if path.suffix.lower() not in RAW_EXTENSIONS:
        raise ValueError("Choose Bayer RAW files or switch to Mono for 16-bit DN frames.")
    with rawpy.imread(str(path)) as raw:
        return bayer(raw, channel)


def characterize(frames, channel, black=0, white=65535, context=None):
    groups = defaultdict(list)
    for frame in frames:
        seconds = float(frame["seconds"])
        if not 0 < seconds < 1e6 or frame["role"] not in ("dark", "flat"):
            raise ValueError("Assign each dark and flat a positive exposure time in seconds.")
        groups[frame["role"], seconds].append(frame["path"])
    darks = sorted(t for role, t in groups if role == "dark")
    if not darks or any(len(group) < 2 for group in groups.values()):
        raise ValueError("Include darks and at least two independent frames per role and exposure.")
    if len({Path(f["path"]).resolve() for f in frames}) != len(frames):
        raise ValueError("Each exposure must be an independent file.")
    reference = None
    done = 0
    def stack(role, t):
        nonlocal reference, done
        mean = None
        m2 = 0.
        clipped = floor = 0
        for n, path in enumerate(groups[role, t], 1):
            if context:
                context.progress(done, len(frames), f"Measuring {role} · {Path(path).name}")
            a, spec = read_plane(path, channel, black, white)
            if reference is None:
                reference = spec
            if reference != spec or spec["white"] <= spec["black"] or a.size < 256:
                raise ValueError("Check matching dimensions, CFA, black and white levels and frame size.")
            clipped += np.count_nonzero(a >= spec["white"] - spec["black"])
            floor += np.count_nonzero(a <= -spec["black"])
            if mean is None:
                mean = a.astype(np.float64)
            else:
                delta = a - mean
                mean += delta/n
                m2 += np.sum(delta * (a - mean))
            done += 1
        variance = float(m2/((n-1)*a.size))
        return mean, dict(role=role, seconds=t, count=n, mean_DN=float(mean.mean()),
                          variance_DN2=variance, temporal_DN=np.sqrt(variance), clipped=clipped/(n*a.size),
                          floor=floor/(n*a.size))

    rows, flat_rows, warnings = [], [], []
    # Visit a matching dark and flat consecutively. Keep only the shortest
    # reference for unmatched times, independent of the number of exposures.
    times = sorted(set(t for _, t in groups))
    if times[0] < darks[0]:
        times.remove(darks[0])
        times.insert(0, darks[0])
    for t in times:
        if ("dark", t) in groups:
            dark, dr = stack("dark", t)
            rows.append(dr)
            if t == darks[0]:
                bias, first = dark, dr
            if t == darks[-1]:
                center = np.median(dark)
                sigma = max(1.4826*np.median(abs(dark-center)), np.sqrt(dr["variance_DN2"]/dr["count"]), .5)
                iy, ix = np.nonzero(dark > center + 6*sigma)
                if len(ix) > 100000:
                    raise ValueError("Over 100,000 hot candidates. Check darkness and black calibration.")
                hot = np.column_stack((reference["x"] + ix*reference["stride"],
                                       reference["y"] + iy*reference["stride"])).tolist()
        else:
            dark, dr = bias, first
        if ("flat", t) not in groups:
            continue
        flat, fr = stack("flat", t)
        signal = fr["mean_DN"] - dr["mean_DN"]
        variance = fr["variance_DN2"]
        if signal <= 0:
            raise ValueError("A flat is no brighter than its dark reference.")
        matched = t == dr["seconds"]
        if not matched:
            warnings.append(f"{t:g} s flat uses shortest dark. PRNU withheld.")
        spatial = (flat-dark).var(ddof=1) - variance/fr["count"] - dr["variance_DN2"]/dr["count"]
        fr.update(signal_DN=signal,
                  SNR=signal/np.sqrt(variance) if variance and fr["clipped"] == 0 else None,
                  PRNU_pct=100*np.sqrt(spatial)/signal if matched and spatial >= 0 and not fr["clipped"] else None,
                  fit=bool(fr["clipped"] == 0 and variance > 0 and
                           .01 < signal/(reference["white"]-reference["black"]) < .7))
        rows.append(fr)
        flat_rows.append(fr)
        del flat
    read = np.sqrt(first["variance_DN2"])
    span = reference["white"] - reference["black"] - first["mean_DN"]
    metrics = {"Read estimate (DN)": read, "Headroom (stops)": np.log2(span/read) if read and span > 0 else None,
               "Hot candidates": len(hot), "Hot threshold (DN)": center+6*sigma}
    metrics["Dynamic range estimate (dB)"] = 20*np.log10(span/read) if read and span > 0 else None
    if not read or span <= 0:
        warnings.append("No usable dark noise floor or headroom. Check black level, exposure and duplicate frames.")
    curves = []
    if any(r["floor"] > .001 or r["clipped"] for r in rows):
        warnings.append("Clipping present. Inspect floor and saturation fractions. Noise estimates may be biased.")
    if flat_rows:
        ordered = sorted(flat_rows, key=lambda r: r["signal_DN"])
        for y in ("variance_DN2", "SNR", "PRNU_pct"):
            points = [(r["signal_DN"], r[y]) for r in ordered if r[y] is not None]
            if points:
                curves.append(dict(title="Photon transfer" if y == "variance_DN2" else y, x="Signal (DN)", y=y, points=points))
        pairs = [(r["signal_DN"], r["variance_DN2"]) for r in ordered if r["fit"]]
        if len(pairs) >= 3 and np.ptp(np.array(pairs)[:, 0]) > .05*span:
            x, y = np.array(pairs).T
            gain, intercept = np.polyfit(x, y, 1)
            fit = gain*x + intercept
            r2 = 1 - np.sum((fit-y)**2)/np.sum((y-y.mean())**2) if np.ptp(y) else 0
            metrics["PTC R²"] = r2
            metrics["PTC intercept (DN²)"] = intercept
            metrics["Slope SE (DN/e⁻)"] = np.sqrt(np.sum((fit-y)**2)/(len(x)-2)/np.sum((x-x.mean())**2))
            curves[0]["fit"] = list(zip(x, fit))
            if gain > 0 and r2 >= .9:
                metrics.update({"Gain (DN/e⁻)": gain, "Read estimate (e⁻)": read/gain})
        if "Gain (DN/e⁻)" not in metrics:
            warnings.append("Gain withheld. Need ≥3 spread-out unsaturated levels, positive slope and R² ≥ 0.90.")
    dark_rows = [r for r in rows if r["role"] == "dark"]
    points = [(r["seconds"], r["mean_DN"]) for r in dark_rows]
    curves.append(dict(title="Dark signal", x="Exposure (s)", y="Mean (DN)", points=points))
    if len(points) >= 2:
        slope = np.polyfit(*np.array(points).T, 1)[0]
        metrics["Dark slope (DN/s)"] = slope
        if slope >= 0 and "Gain (DN/e⁻)" in metrics:
            metrics["Dark current (e⁻/s)"] = slope/metrics["Gain (DN/e⁻)"]
        elif slope < 0:
            warnings.append("Negative dark slope. Check temperature, offsets and repeatability.")
    curves.append(dict(title="Hot pixel candidates", x="Visible column", y="Visible row", points=hot,
                       scatter=True, shape=reference["shape"]))
    return dict(metrics=metrics, curves=curves, rows=rows, plane=reference, warnings=warnings)
