from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Photo:
    id: int
    path: str
    filename: str
    size: int
    mtime_ns: int
    width: int
    height: int
    metadata: dict = field(default_factory=dict)
    rating: int = 0
    favorite: bool = False
    flag: str = "review"
    tags: str = ""
    notes: str = ""
    missing: bool = False
    quality: float | None = None
    issues: str = ""
    sha256: str = ""
    phash: str = ""


@dataclass
class LibraryFilter:
    search: str = ""
    min_rating: int = 0
    favorite: bool = False
    flag: str = ""
    camera: str = ""
    lens: str = ""
    file_type: str = ""
    date_from: str = ""
    date_to: str = ""
    iso_min: float | None = None
    iso_max: float | None = None
    focal_min: float | None = None
    focal_max: float | None = None
    album_id: int | None = None
    issue: str = ""
    missing_only: bool = False
