from __future__ import annotations

from dataclasses import asdict, dataclass, fields

import cv2
import numpy as np


@dataclass
class Adjustments:
    exposure: float = 0
    brightness: float = 0
    contrast: float = 0
    highlights: float = 0
    shadows: float = 0
    saturation: float = 0
    vibrance: float = 0
    gamma: float = 1
    temperature: float = 0
    tint: float = 0
    sharpness: float = 0
    luminance_nr: float = 0
    color_nr: float = 0
    grayscale: bool = False
    rotation: int = 0
    flip_h: bool = False
    flip_v: bool = False
    crop: tuple[float, float, float, float] | None = None

    @classmethod
    def from_dict(cls, values: dict) -> Adjustments:
        return cls(**{k: v for k, v in values.items() if k in {f.name for f in fields(cls)}})

    def to_dict(self) -> dict:
        return asdict(self)


def apply_adjustments(rgb: np.ndarray, adjustments: Adjustments) -> np.ndarray:
    a = adjustments
    if not 0.1 <= a.gamma <= 5 or not -5 <= a.exposure <= 5:
        raise ValueError("Gamma must be 0.1–5 and exposure must be within ±5 stops.")
    image = rgb.astype(np.float32) / 255
    if a.crop is not None:
        x1, y1, x2, y2 = a.crop
        if not 0 <= x1 < x2 <= 1 or not 0 <= y1 < y2 <= 1:
            raise ValueError("Crop must be a nonempty rectangle inside the photograph.")
        h, w = image.shape[:2]
        image = image[round(y1 * h):max(round(y1 * h) + 1, round(y2 * h)), round(x1 * w):max(round(x1 * w) + 1, round(x2 * w))]
    if a.exposure:
        linear = np.where(image <= 0.04045, image / 12.92, ((image + 0.055) / 1.055) ** 2.4)
        linear = np.clip(linear * 2 ** a.exposure, 0, 1)
        image = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    y = image @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    image += (a.brightness / 100 + a.shadows / 100 * (1 - y) ** 3 * 0.5 + a.highlights / 100 * y ** 3 * 0.5)[..., None]
    image = (image - 0.5) * (1 + a.contrast / 100) + 0.5
    image *= np.array([1 + a.temperature / 400, 1 + a.tint / 400, 1 - a.temperature / 400], np.float32)
    image = np.clip(image, 0, 1) ** (1 / a.gamma)
    y = (image @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
    saturation = image.max(axis=2, keepdims=True) - image.min(axis=2, keepdims=True)
    image = y + (image - y) * (1 + a.saturation / 100 + a.vibrance / 100 * (1 - saturation))
    if a.grayscale:
        image = np.repeat(y, 3, axis=2)
    output = np.clip(np.rint(image * 255), 0, 255).astype(np.uint8)
    if a.luminance_nr > 0 or a.color_nr > 0:
        lab = cv2.cvtColor(output, cv2.COLOR_RGB2LAB)
        if a.luminance_nr > 0:
            blend = a.luminance_nr / 100
            lab[..., 0] = cv2.addWeighted(lab[..., 0], 1 - blend, cv2.GaussianBlur(lab[..., 0], (0, 0), 1.2), blend, 0)
        if a.color_nr > 0:
            for channel in (1, 2):
                lab[..., channel] = cv2.addWeighted(lab[..., channel], 1 - a.color_nr / 100, cv2.GaussianBlur(lab[..., channel], (0, 0), 2), a.color_nr / 100, 0)
        output = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    if a.sharpness:
        output = cv2.addWeighted(output, 1 + a.sharpness / 50, cv2.GaussianBlur(output, (0, 0), 1), -a.sharpness / 50, 0)
    angle = a.rotation % 360
    if angle in (90, 180, 270):
        output = np.rot90(output, -(angle // 90))
    elif angle:
        h, w = output.shape[:2]
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1)
        new_w = int(h * abs(matrix[0, 1]) + w * abs(matrix[0, 0]))
        new_h = int(h * abs(matrix[0, 0]) + w * abs(matrix[0, 1]))
        matrix[0, 2] += (new_w - w) / 2
        matrix[1, 2] += (new_h - h) / 2
        output = cv2.warpAffine(output, matrix, (new_w, new_h), borderValue=(128, 128, 128))
    if a.flip_h:
        output = output[:, ::-1]
    if a.flip_v:
        output = output[::-1]
    return np.ascontiguousarray(output)
