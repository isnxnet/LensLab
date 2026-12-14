"""Optical bench measurements on linear relative RGB, coordinates in source pixels."""
import cv2
import numpy as np


def luminance(rgb):
    return rgb @ np.array([.2126, .7152, .0722], np.float32)


def _edge_positions(rows):
    # Subpixel crossing at each row's local mid-level after gentle smoothing.
    smoothed = cv2.GaussianBlur(rows.astype(np.float32), (5, 1), .85)
    left, right = [np.median(a, axis=1) for a in (rows[:, :6], rows[:, -6:])]
    sign = np.sign(np.median(right - left))
    valid = (right - left) * sign > .04
    offset = (smoothed - ((left + right) / 2)[:, None]) * sign
    crosses = (offset[:, :-1] < 0) & (offset[:, 1:] >= 0)
    valid &= crosses.sum(axis=1) == 1
    if valid.mean() < .85:
        raise ValueError("Select one clean, high-contrast edge with clear margins on each side.")
    i = np.flatnonzero(valid)
    j = crosses[i].argmax(axis=1)
    x = j - offset[i, j] / (offset[i, j+1] - offset[i, j])
    return i, x


def slanted_edge(rgb, pitch_um=0, height=None):
    if min(rgb.shape[:2]) < 48:
        raise ValueError("Use an edge region at least 48 × 48 pixels.")
    image = luminance(rgb)
    horizontal = np.abs(np.diff(image, axis=0)).mean() > np.abs(np.diff(image, axis=1)).mean()
    if horizontal:
        image, rgb = image.T, rgb.transpose(1, 0, 2)
    i, x = _edge_positions(image)
    slope, intercept = np.polyfit(i, x, 1)
    angle = np.degrees(np.arctan(abs(slope)))
    residual = x - (slope*i + intercept)
    if not 2 <= angle <= 12 or np.std(residual) > .65:
        raise ValueError("Use a straight edge tilted 2–12° from vertical or horizontal.")
    normal = np.hypot(1, slope)
    radius = int(min(32, x.min() - 2, image.shape[1] - x.max() - 3) / normal)
    if radius < 12:
        raise ValueError("Leave at least 15 pixels on both sides of the edge.")
    # Bin by signed perpendicular distance to the fitted line at four samples/pixel.
    distance = (np.arange(image.shape[1]) - (i[:, None]*slope + intercept)) / normal
    bins = np.floor((distance + radius)*4).astype(int)
    take = (bins >= 0) & (bins < 8*radius)
    counts = np.bincount(bins[take], minlength=8*radius)
    if counts.min() < 3:
        raise ValueError("Insufficient phase coverage. Change the tilt or use a longer edge.")
    esf = np.bincount(bins[take], weights=image[i][take]) / counts
    lsf = np.gradient(esf, .25) * np.hamming(len(esf))
    freq = np.fft.rfftfreq(2048, .25)[:257]
    response = np.abs(np.fft.rfft(lsf, 2048))[:257]
    if response[0] < .03:
        raise ValueError("Insufficient edge contrast.")
    mtf = response / response[0] / np.sinc(freq / 2)
    def crossing(level):
        below = np.flatnonzero(mtf <= level)
        if not len(below):
            return None
        k = below[0]
        return float(np.interp(level, mtf[k-1:k+1][::-1], freq[k-1:k+1][::-1]))
    half = crossing(.5)
    metrics = {"MTF50 (cy/px)": half, "MTF10 (cy/px)": crossing(.1),
               "MTF at Nyquist": float(mtf[-1]), "Edge tilt (°)": float(angle),
               "Fit RMS (px)": float(np.std(residual)), "Normal axis": "y" if horizontal else "x"}
    if half:
        metrics["MTF50 (LW/PH)"] = 2 * half * (height or rgb.shape[1 if horizontal else 0])
        if pitch_um > 0:
            metrics["MTF50 (lp/mm)"] = 1000 * half / pitch_um
    centers = []
    for channel in rgb.transpose(2, 0, 1):
        try:
            rows, positions = _edge_positions(channel)
            centers.append(float(np.median((positions - slope*rows - intercept) / normal)))
        except ValueError:
            centers.append(None)
    for name, index in (("R−G (px)", 0), ("B−G (px)", 2)):
        metrics[name] = None if None in (centers[index], centers[1]) else centers[index] - centers[1]
    return dict(metrics=metrics, curves=[
        dict(title="Modulation transfer", x="Cycles / pixel", y="MTF", points=list(zip(freq, mtf))),
        dict(title="Edge spread", x="Distance (px)", y="Relative luminance",
             points=list(zip((np.arange(len(esf))+.5)/4-radius, esf)))])


def field_map(rgb, flat=False, n=7):
    gray = luminance(rgb)
    if min(gray.shape) < 8*n:
        raise ValueError("Use a larger field for spatial analysis.")
    if flat and ((gray >= .995).mean() > .005 or (gray <= .001).mean() > .005):
        raise ValueError("Flat field contains clipped or unilluminated areas.")
    if not flat:
        gray = cv2.Sobel(gray, cv2.CV_32F, 1, 0)**2 + cv2.Sobel(gray, cv2.CV_32F, 0, 1)**2
    grid = np.array([[p.mean(dtype=float) for p in np.array_split(row, n, axis=1)]
                     for row in np.array_split(gray, n)])
    center = grid[n//2, n//2]
    if center <= 0:
        raise ValueError("No measurable signal at the center.")
    ratios = grid / center
    corners = ratios[::n-1, ::n-1]
    metrics = {"Center": center, "Corners / center (%)": corners.mean()*100,
               "Weakest corner (%)": corners.min()*100}
    if flat:
        if grid.min() <= 0:
            raise ValueError("Flat contains a zero cell.")
        grid = -np.log2(ratios)
        metrics["Mean corner loss (EV)"] = grid[::n-1, ::n-1].mean()
    else:
        grid = ratios * 100
    return dict(metrics=metrics, grid=grid, unit="Light loss (EV)" if flat else "Gradient energy (% of center)")


def calibrate(images, cols, rows):
    board = np.zeros((rows*cols, 3), np.float32)
    board[:, :2] = np.mgrid[:cols, :rows].T.reshape(-1, 2)
    points, size = [], None
    for index, image in enumerate(images, 1):
        gray = np.rint(np.sqrt(luminance(image).clip(0, 1))*255).astype(np.uint8)
        if size and size != gray.shape[::-1]:
            raise ValueError("All calibration frames must have identical dimensions.")
        size = gray.shape[::-1]
        found, corners = cv2.findChessboardCornersSB(gray, (cols, rows), flags=cv2.CALIB_CB_NORMALIZE_IMAGE)
        if not found:
            raise ValueError(f"Board missing in frame {index}. Check internal corner counts and visibility.")
        points.append(corners)
    if len(points) < 5:
        raise ValueError("Select at least five different checkerboard poses.")
    rms, matrix, dist, rotations, translations = cv2.calibrateCamera(
        [board]*len(points), points, size, None, None, flags=cv2.CALIB_FIX_K3)
    normals = np.array([cv2.Rodrigues(r)[0][:, 2] for r in rotations])
    if (not np.isfinite(rms) or rms > 2 or np.std(normals, axis=0).max() < .04
            or not np.isfinite(dist).all() or not .1 < matrix[0, 0]/max(size) < 20):
        raise ValueError("Unstable calibration. Vary board angles, fill the field and check sharpness.")
    errors = []
    for i, (r, t) in enumerate(zip(rotations, translations)):
        projected = cv2.projectPoints(board, r, t, matrix, dist)[0]
        errors.append((i+1, np.sqrt(np.mean(np.sum((projected-points[i])**2, axis=2)))))
    return dict(metrics={"Reprojection RMS (px)": rms, **dict(zip(("k1", "k2", "p1", "p2"), dist.ravel()))},
                calibration=dict(size=size, matrix=matrix, distortion=dist.ravel()),
                curves=[dict(title="Reprojection residuals", x="View", y="RMS (px)", points=errors)])
