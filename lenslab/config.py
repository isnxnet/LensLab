from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from platformdirs import user_cache_path, user_data_path


def data_dir() -> Path:
    path = Path(os.environ["LENSLAB_HOME"]) if os.environ.get("LENSLAB_HOME") else user_data_path("LensLab", appauthor=False)
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    path = data_dir() / "cache" if os.environ.get("LENSLAB_HOME") else user_cache_path("LensLab", appauthor=False)
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Settings:
    theme: str = "dark"
    accent: str = "#66a6ff"
    import_folder: str = ""
    export_folder: str = ""
    thumbnail_size: int = 180
    cache_location: str = ""
    cache_limit_mb: int = 1024
    analysis_size: int = 1600
    shadow_threshold: int = 2
    highlight_threshold: int = 253
    noise_confidence: float = 0.15
    region_grid: int = 6
    palette_size: int = 6
    raw_preview: bool = True
    export_quality: int = 92
    units: str = "pixels"
    quality_weights: dict[str, float] = field(default_factory=lambda: {"sharpness": 3, "clipping": 2, "noise": 2, "contrast": 1, "resolution": 1})
    last_library: str = ""
    window_geometry: str = ""
    panel_state: str = ""
    sidebar_visible: bool = True

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        path = path or data_dir() / "settings.json"
        try:
            values = json.loads(path.read_text(encoding="utf-8"))
            obj = cls(**{k: v for k, v in values.items() if k in {f.name for f in fields(cls)}})
            obj.validate()
            return obj
        except (OSError, ValueError, TypeError, AttributeError):
            return cls()

    def validate(self) -> None:
        if self.theme not in ("dark", "light"):
            raise ValueError("Choose a dark or light theme.")
        if len(self.accent) != 7 or not self.accent.startswith("#"):
            raise ValueError("Accent must be a six-digit HEX color.")
        int(self.accent[1:], 16)
        if not 0 <= self.shadow_threshold < self.highlight_threshold <= 255:
            raise ValueError("Shadow threshold must be below highlight threshold (0–255).")
        for key, low, high in (("analysis_size", 256, 8192), ("thumbnail_size", 80, 360), ("cache_limit_mb", 16, 65536), ("region_grid", 2, 16), ("palette_size", 3, 12), ("export_quality", 1, 100)):
            if not low <= getattr(self, key) <= high:
                raise ValueError(f"{key.replace('_', ' ').title()} must be between {low} and {high}.")
        if not 0 <= self.noise_confidence <= 1:
            raise ValueError("Noise confidence must be between 0 and 1.")
        if any(not 0 <= v <= 10 for v in self.quality_weights.values()):
            raise ValueError("Quality weights must be between 0 and 10.")

    def save(self, path: Path | None = None) -> None:
        from lenslab.core.files import atomic_write
        self.validate()
        atomic_write(path or data_dir() / "settings.json", json.dumps(asdict(self), indent=2).encode())

    def analysis_options(self) -> dict:
        return {"max_size": self.analysis_size, "shadow": self.shadow_threshold, "highlight": self.highlight_threshold,
                "grid": self.region_grid, "palette_size": self.palette_size,
                "noise_confidence": self.noise_confidence, "weights": self.quality_weights}
