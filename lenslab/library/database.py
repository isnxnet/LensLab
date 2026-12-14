from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
 id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, filename TEXT NOT NULL,
 size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
 metadata TEXT NOT NULL DEFAULT '{}', rating INTEGER NOT NULL DEFAULT 0 CHECK(rating BETWEEN 0 AND 5),
 favorite INTEGER NOT NULL DEFAULT 0, flag TEXT NOT NULL DEFAULT 'review' CHECK(flag IN ('review','accepted','rejected')),
 tags TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', missing INTEGER NOT NULL DEFAULT 0,
 quality REAL, issues TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL DEFAULT '', phash TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS photos_sha ON photos(sha256);
CREATE INDEX IF NOT EXISTS photos_rating ON photos(rating);
CREATE INDEX IF NOT EXISTS photos_filename ON photos(filename);
CREATE INDEX IF NOT EXISTS photos_display_order ON photos(filename COLLATE NOCASE, id);
CREATE TABLE IF NOT EXISTS measurements (
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
 notes TEXT NOT NULL, snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS roots (path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS albums (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS album_photos (
 album_id INTEGER REFERENCES albums(id) ON DELETE CASCADE,
 photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE, PRIMARY KEY(album_id, photo_id)
);
CREATE INDEX IF NOT EXISTS album_photos_photo ON album_photos(photo_id);
CREATE TABLE IF NOT EXISTS analyses (
 photo_id INTEGER REFERENCES photos(id) ON DELETE CASCADE, cache_key TEXT NOT NULL,
 result TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(photo_id, cache_key)
);
CREATE TABLE IF NOT EXISTS recipes (photo_id INTEGER PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE, parameters TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS presets (name TEXT PRIMARY KEY, parameters TEXT NOT NULL);
PRAGMA user_version = 1;
PRAGMA application_id = 1280065858;
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self.path.stat().st_size:
            # Inspect in read-only mode before enabling WAL or applying any schema.
            # Opening an unrelated application's SQLite database must not mutate it.
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as existing:
                version = existing.execute("PRAGMA user_version").fetchone()[0]
                if version > 1:
                    raise ValueError("This library was created by a newer LensLab version.")
                application_id = existing.execute("PRAGMA application_id").fetchone()[0]
                tables = {row[0] for row in existing.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
                legacy_tables = {"photos", "roots", "albums", "album_photos", "analyses", "recipes", "presets"}
                if tables and application_id != 1280065858 and not legacy_tables <= tables:
                    raise ValueError("This SQLite file is not a LensLab library. Choose or create a LensLab library instead.")
        with self.connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > 1:
                raise ValueError("This library was created by a newer LensLab version.")
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        try:
            with connection:
                yield connection
        finally:
            connection.close()
