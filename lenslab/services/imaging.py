"""High precision composition. Float32 linear RGB until the final transfer function."""
from pathlib import Path
import shutil
import subprocess
import uuid

import cv2
import numpy as np
import rawpy

from lenslab.analysis.optics import luminance
from lenslab.core.files import atomic_write
from lenslab.core.image_loader import SUPPORTED_EXTENSIONS, load_image
from lenslab.core.raw_decoder import RAW_EXTENSIONS


def linear_rgb(path, linear=False):
    path = Path(path)
    if path.suffix.lower() in RAW_EXTENSIONS:
        with rawpy.imread(str(path)) as raw:
            rgb = raw.postprocess(output_bps=16, use_camera_wb=True, no_auto_bright=True,
                                  gamma=(1, 1), output_color=rawpy.ColorSpace.sRGB)
        return rgb.astype(np.float32)/65535
    if path.suffix.lower() in (".tif", ".tiff", ".png"):
        data = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_ANYDEPTH)
        if data is None or data.dtype not in (np.uint8, np.uint16):
            raise ValueError(f"Require integer 8/16-bit raster: {path.name}")
        rgb = cv2.cvtColor(data, cv2.COLOR_BGR2RGB).astype(np.float32)/np.iinfo(data.dtype).max
    else:
        rgb = load_image(path).rgb.astype(np.float32)/255
    if linear:
        return rgb
    return np.where(rgb <= .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4)


def encode(rgb, maximum=65535):
    a = rgb.clip(0, 1)
    encoded = np.where(a <= .0031308, 12.92*a, 1.055*a**(1/2.4)-.055)
    return np.rint(encoded*maximum).astype(np.uint16 if maximum == 65535 else np.uint8)


def register(reference, moving):
    if reference.shape != moving.shape:
        raise ValueError("Registration requires equal dimensions.")
    h, w = reference.shape[:2]
    scale = min(1, 1500/max(w, h))
    def proxy(image):
        a = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(a, cv2.COLOR_RGB2GRAY).astype(np.float32)
    a, b = proxy(reference), proxy(moving)
    if min(a.std(), b.std()) < 1e-6:
        raise ValueError("Insufficient texture for alignment.")
    def features(img):
        u = cv2.normalize(img, None, 0, 255, cv2.NORM_MINMAX, cv2.CV_8U)
        return cv2.ORB_create(3000).detectAndCompute(u, None)
    ka, da = features(a)
    kb, db = features(b)
    matrix = None
    if da is not None and db is not None and len(db) >= 2:
        matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2)
        pairs = [(ka[m.queryIdx].pt, kb[m.trainIdx].pt) for m, n in matches if m.distance < .75*n.distance]
        if len(pairs) >= 10:
            matrix, mask = cv2.estimateAffinePartial2D(*np.float32(pairs).transpose(1, 0, 2).copy())
            if matrix is not None and mask.sum() < 8:
                matrix = None
    if matrix is None:
        shift, score = cv2.phaseCorrelate(a, b)
        matrix = np.eye(2, 3)
        if score > .1:
            matrix[:, 2] = shift
    try:
        score, matrix = cv2.findTransformECC(a, b, matrix.astype(np.float32), cv2.MOTION_AFFINE,
                                             (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 60, 1e-6))
    except cv2.error as exc:
        raise ValueError("Could not align frames. Check overlap and texture.") from exc
    if not score >= .65 or not .7 < np.linalg.det(matrix[:, :2]) < 1.4:
        raise ValueError("Unreliable alignment. Use a stable camera or inspect frames manually.")
    matrix[:, 2] /= scale
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    valid = cv2.warpAffine(np.ones((h, w), np.float32), matrix, (w, h), flags=flags) > .999
    if valid.mean() < .65:
        raise ValueError("Less than 65% overlap.")
    return cv2.warpAffine(moving, matrix, (w, h), flags=flags), valid


def correct(rgb, profile):
    h, w = rgb.shape[:2]
    matrix, dist = np.asarray(profile["matrix"], float), np.asarray(profile["distortion"], float)
    if (tuple(profile["size"]) != (w, h) or matrix.shape != (3, 3) or dist.shape != (5,)
            or not np.isfinite(matrix).all() or not np.isfinite(dist).all() or min(matrix[0, 0], matrix[1, 1]) <= 0):
        raise ValueError("Calibration must be finite and match source orientation and dimensions.")
    return cv2.undistort(rgb, matrix, dist)


def compose(images, mode, times=(), align=True, context=None):
    reference = None
    total = weights = None
    for i, rgb in enumerate(images):
        if context:
            context.check()
        if reference is None:
            reference = rgb
            total = np.zeros_like(rgb)
            weights = np.zeros(rgb.shape[:2], np.float32)
        if rgb.shape != reference.shape:
            raise ValueError("Choose matching image sizes.")
        valid = None
        if i and (align or mode == "Register"):
            rgb, valid = register(reference, rgb)
        if mode == "Register":
            if i:
                return rgb
            continue
        if mode == "Focus stack":
            gray = luminance(rgb)
            lap = cv2.Laplacian(cv2.GaussianBlur(gray, (5, 5), .8), cv2.CV_32F)
            weight = cv2.GaussianBlur(lap**2, (0, 0), 3)**2 + 1e-14
        elif mode == "HDR merge":
            if i >= len(times) or not 0 < times[i] < 1e6:
                raise ValueError("Each HDR input needs its shutter duration in seconds.")
            peak = rgb.max(axis=2)
            weight = np.minimum(peak, 1-peak).clip(0, .5)
            weight[peak >= .99] = 0
            rgb = rgb/times[i]
        else:
            raise ValueError("Unknown merge mode.")
        if valid is not None:
            weight *= cv2.erode(valid.astype(np.uint8), np.ones((15, 15), np.uint8))
        total += weight[..., None] * rgb
        weights += weight
    if reference is None or i == 0:
        raise ValueError("Choose at least two photographs.")
    if mode == "HDR merge":
        if len(set(times)) < 2:
            raise ValueError("HDR requires different shutter times.")
        reference = reference/times[0]
    return np.divide(total, weights[..., None], out=reference.copy(), where=weights[..., None] > 0)


def render(photos, mode, target, *, linear=False, align=True, ev=0, profile=None, times=None, context=None):
    def frames():
        for i, p in enumerate(photos):
            if context:
                context.progress(i, len(photos), p.filename)
            yield linear_rgb(p.path, linear)
    if not photos:
        raise ValueError("Choose photographs in Library.")
    if mode in ("Develop", "Lens correction"):
        rgb = next(frames())
        if mode == "Lens correction":
            rgb = correct(rgb, profile)
    else:
        if mode == "HDR merge":
            for key in ("iso", "aperture"):
                if len({p.metadata[key] for p in photos if p.metadata.get(key)}) > 1:
                    raise ValueError(f"Use a fixed {key} for shutter bracketing.")
            if times is None:
                times = []
                for p in photos:
                    value = p.metadata.get("shutter")
                    if not value and Path(p.path).suffix.lower() in RAW_EXTENSIONS:
                        with rawpy.imread(str(p.path)) as raw:
                            value = raw.other.shutter
                    times.append(float(value or 0))
        rgb = compose(frames(), mode, times, align, context)
    target = Path(target)
    suffix = target.suffix.lower()
    if context:
        context.check()
    if suffix == ".hdr" and mode == "HDR merge":
        out = rgb
    elif suffix in (".tiff", ".tif", ".png"):
        if mode == "HDR merge":
            rgb *= .18/max(float(np.median(luminance(rgb))), 1e-6)
            rgb *= 2.**ev
            rgb /= 1+rgb
        else:
            rgb *= 2.**ev
        out = encode(rgb)
    else:
        raise ValueError("Save a 16-bit TIFF/PNG or an HDR merge as Radiance .hdr.")
    ok, data = cv2.imencode(suffix, cv2.cvtColor(out, cv2.COLOR_RGB2BGR))
    if not ok:
        raise ValueError("Image encoding failed.")
    return atomic_write(target, data.tobytes(), overwrite=False)


def scopes(rgb):
    h, w = rgb.shape[:2]
    x = np.tile(np.arange(w)*256//w, h)
    parade = np.zeros((256, 768, 3), np.uint8)
    for c in range(3):
        counts = np.bincount((255-rgb[..., c].ravel()).astype(int)*256+x, minlength=65536)
        parade[:, c*256:(c+1)*256, c] = np.clip(60*np.log1p(counts.reshape(256, 256)), 0, 255)
    data = rgb.reshape(-1, 3).astype(np.float32)/255
    y = luminance(data)
    cb, cr = (data[:, 2]-y)/1.8556, (data[:, 0]-y)/1.5748
    vector = np.histogram2d(-cr, cb, 256, range=[[-.5, .5], [-.5, .5]])[0]
    return parade, np.log1p(vector)


def capture(folder):
    binary = shutil.which("gphoto2")
    if not binary:
        raise ValueError("Install gPhoto2 CLI with a compatible camera, or monitor a camera utility’s output folder.")
    # Unique directory also protects simultaneous RAW + JPEG captures.
    destination = Path(folder).resolve() / ("capture-" + uuid.uuid4().hex[:12])
    destination.mkdir()
    result = subprocess.run([binary, "--keep", "--filename", "frame-%n.%C", "--capture-image-and-download"],
                            cwd=destination, timeout=120, capture_output=True, text=True, errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    files = [p for p in destination.iterdir() if p.suffix.lower() in SUPPORTED_EXTENSIONS and p.is_file()]
    if result.returncode or not files:
        raise ValueError(f"Capture failed. Check camera and {destination}. {result.stderr[-400:]}")
    return files
