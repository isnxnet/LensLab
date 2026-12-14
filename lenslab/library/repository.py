from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from lenslab.library.database import Database
from lenslab.library.models import LibraryFilter, Photo


def _photo(row) -> Photo:
    values = dict(row)
    values["metadata"] = json.loads(values["metadata"])
    for key in ("favorite", "missing"):
        values[key] = bool(values[key])
    return Photo(**values)


class Repository:
    def __init__(self, path: Path | str):
        self.db = Database(path)

    def get(self, photo_id: int) -> Photo | None:
        with self.db.connect() as db:
            row = db.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
            return _photo(row) if row else None

    def by_path(self, path: Path) -> Photo | None:
        with self.db.connect() as db:
            row = db.execute("SELECT * FROM photos WHERE path=?", (str(path.resolve()),)).fetchone()
            return _photo(row) if row else None

    def query(self, filters: LibraryFilter | None = None, *, sort: str = "filename", descending: bool = False,
              limit: int | None = None, offset: int = 0, count_only: bool = False) -> list[Photo] | int:
        f = filters or LibraryFilter()
        clauses, values = [], []
        def add(sql, *args):
            clauses.append(sql)
            values.extend(args)
        if f.search:
            terms = [term for term in f.search.split() if term]
            for term in terms:
                escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                add("(filename || ' ' || tags || ' ' || notes || ' ' || metadata) LIKE ? ESCAPE '\\'", f"%{escaped}%")
        if f.min_rating:
            add("rating >= ?", f.min_rating)
        if f.favorite:
            add("favorite = 1")
        if f.flag:
            add("flag = ?", f.flag)
        if f.missing_only:
            add("missing = 1")
        for field in ("camera", "lens"):
            if getattr(f, field):
                add(f"json_extract(metadata, '$.{field}') = ?", getattr(f, field))
        if f.file_type:
            add("LOWER(json_extract(metadata, '$.file_format')) = ?", f.file_type.lower().lstrip("."))
        for field, operator, key in (("date_from", ">=", "captured"), ("date_to", "<=", "captured")):
            if getattr(f, field):
                add(f"substr(replace(json_extract(metadata, '$.{key}'), ':', '-'), 1, 10) {operator} ?", getattr(f, field))
        for field, operator, key in (("iso_min", ">=", "iso"), ("iso_max", "<=", "iso"), ("focal_min", ">=", "focal_length"), ("focal_max", "<=", "focal_length")):
            if getattr(f, field) is not None:
                add(f"CAST(json_extract(metadata, '$.{key}') AS REAL) {operator} ?", getattr(f, field))
        if f.album_id is not None:
            add("id IN (SELECT photo_id FROM album_photos WHERE album_id=?)", f.album_id)
        if f.issue:
            add("issues LIKE ?", f"%{f.issue}%")
        sort_columns = {"filename": "filename COLLATE NOCASE", "rating": "rating", "quality": "quality", "size": "size", "captured": "json_extract(metadata, '$.captured')", "camera": "json_extract(metadata, '$.camera')", "iso": "CAST(json_extract(metadata, '$.iso') AS REAL)", "resolution": "width*height"}
        sort_columns["lens"] = "json_extract(metadata, '$.lens')"
        for key in ("aperture", "shutter", "focal_length"):
            sort_columns[key] = f"CAST(json_extract(metadata, '$.{key}') AS REAL)"
        if sort not in sort_columns:
            raise ValueError("Unknown sort column.")
        where = (" WHERE " + " AND ".join(clauses) if clauses else "")
        if count_only:
            with self.db.connect() as db:
                return db.execute("SELECT COUNT(*) FROM photos"+where, values).fetchone()[0]
        sql = "SELECT * FROM photos" + where
        sql += f" ORDER BY {sort_columns[sort]} {'DESC' if descending else 'ASC'}, id"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            values.extend([limit, offset])
        with self.db.connect() as db:
            return [_photo(row) for row in db.execute(sql, values)]

    def analysis_summary(self, photos, ctx):
        """Read only plotted metrics without opening a connection per photo."""
        result = {}
        with self.db.connect() as db:
            for start in range(0, len(photos), 500):
                ctx.check()
                ids = [p.id for p in photos[start:start+500]]
                placeholders = ",".join("?" for _ in ids)
                for key, detail, noise in db.execute(f"""SELECT photo_id,
                        json_extract(result,'$.sharpness.laplacian'), json_extract(result,'$.noise.luminance_sigma')
                        FROM analyses WHERE photo_id IN ({placeholders}) ORDER BY created""", ids):
                    result[key] = {"sharpness":{"laplacian":detail}, "noise":{"luminance_sigma":noise}}
        return result

    def upsert(self, path: Path, metadata: dict, sha256: str = "", phash: str = "") -> int:
        path = path.resolve()
        stat = path.stat()
        with self.db.connect() as db:
            previous = db.execute("SELECT id,size,mtime_ns FROM photos WHERE path=?", (str(path),)).fetchone()
            if previous and (previous["size"] != stat.st_size or previous["mtime_ns"] != stat.st_mtime_ns):
                db.execute("DELETE FROM analyses WHERE photo_id=?", (previous["id"],))
                db.execute("UPDATE photos SET quality=NULL, issues='' WHERE id=?", (previous["id"],))
            db.execute("""INSERT INTO photos(path,filename,size,mtime_ns,width,height,metadata,sha256,phash)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET size=excluded.size,mtime_ns=excluded.mtime_ns,
                width=excluded.width,height=excluded.height,metadata=excluded.metadata,sha256=excluded.sha256,phash=excluded.phash,missing=0""",
                (str(path), path.name, stat.st_size, stat.st_mtime_ns, metadata.get("width", 0), metadata.get("height", 0), json.dumps(metadata), sha256, phash))
            return int(db.execute("SELECT id FROM photos WHERE path=?", (str(path),)).fetchone()[0])

    def update(self, ids: list[int], **changes) -> None:
        allowed = {"rating", "favorite", "flag", "tags", "notes", "missing", "quality", "issues", "path", "filename"}
        if not changes or not set(changes) <= allowed:
            raise ValueError("Invalid library update.")
        if "rating" in changes and not 0 <= changes["rating"] <= 5:
            raise ValueError("Rating must be between 0 and 5.")
        if "flag" in changes and changes["flag"] not in ("review", "accepted", "rejected"):
            raise ValueError("Choose accepted, rejected or review.")
        with self.db.connect() as db:
            db.executemany("UPDATE photos SET " + ",".join(f"{key}=?" for key in changes) + " WHERE id=?", [(*changes.values(), photo_id) for photo_id in ids])

    def remove_references(self, ids: list[int]) -> None:
        with self.db.connect() as db:
            db.executemany("DELETE FROM photos WHERE id=?", [(photo_id,) for photo_id in ids])

    def add_root(self, root: Path) -> None:
        with self.db.connect() as db:
            db.execute("INSERT OR IGNORE INTO roots(path) VALUES(?)", (str(root.resolve()),))

    def roots(self) -> list[Path]:
        with self.db.connect() as db:
            return [Path(row[0]) for row in db.execute("SELECT path FROM roots ORDER BY path")]

    def refresh_missing(self) -> int:
        with self.db.connect() as db:
            changes, count = [], 0
            for row in db.execute("SELECT id,path,missing FROM photos"):
                missing = not Path(row["path"]).is_file()
                count += missing
                if missing != row["missing"]:
                    changes.append((missing, row["id"], row["path"]))
            db.executemany("UPDATE photos SET missing=? WHERE id=? AND path=?", changes)
            return count

    def save_measurement(self, record, name, notes):
        with self.db.connect() as db:
            return db.execute("INSERT INTO measurements(kind,name,notes,snapshot) VALUES(?,?,?,?)",
                (record["kind"], name, notes, json.dumps(record, allow_nan=False))).lastrowid

    def measurements(self, kind):
        with self.db.connect() as db:
            return [tuple(r) for r in db.execute(
                "SELECT id,name FROM measurements WHERE kind=? ORDER BY id DESC", (kind,))]

    def measurement(self, key):
        with self.db.connect() as db:
            row = db.execute("SELECT name,notes,snapshot FROM measurements WHERE id=?", (key,)).fetchone()
            return dict(json.loads(row["snapshot"]), name=row["name"], notes=row["notes"])

    def annotate(self, key, name, notes):
        with self.db.connect() as db:
            db.execute("UPDATE measurements SET name=?,notes=? WHERE id=?", (name, notes, key))

    def relocate_match(self, path: Path, sha256: str) -> int | None:
        if not sha256:
            return None
        with self.db.connect() as db:
            matches = db.execute("SELECT id,path FROM photos WHERE sha256=?", (sha256,)).fetchall()
            missing = [row for row in matches if not Path(row["path"]).exists()]
            if len(missing) == 1:
                photo_id = missing[0]["id"]
                db.execute("UPDATE photos SET path=?,filename=?,missing=0 WHERE id=?", (str(path.resolve()), path.name, photo_id))
                return photo_id
        return None

    def create_album(self, name: str) -> int:
        if not name.strip():
            raise ValueError("Enter an album name.")
        with self.db.connect() as db:
            db.execute("INSERT OR IGNORE INTO albums(name) VALUES(?)", (name.strip(),))
            return int(db.execute("SELECT id FROM albums WHERE name=?", (name.strip(),)).fetchone()[0])

    def albums(self) -> list[tuple[int, str, int]]:
        with self.db.connect() as db:
            return [tuple(row) for row in db.execute("SELECT a.id,a.name,COUNT(ap.photo_id) FROM albums a LEFT JOIN album_photos ap ON a.id=ap.album_id GROUP BY a.id ORDER BY a.name")]

    def album_members(self, album_id: int, ids: list[int], *, remove: bool = False) -> None:
        with self.db.connect() as db:
            statement = "DELETE FROM album_photos WHERE album_id=? AND photo_id=?" if remove else "INSERT OR IGNORE INTO album_photos(album_id,photo_id) VALUES(?,?)"
            db.executemany(statement, [(album_id, photo_id) for photo_id in ids])

    def delete_album(self, album_id: int) -> None:
        with self.db.connect() as db:
            db.execute("DELETE FROM albums WHERE id=?", (album_id,))

    def cached_analysis(self, photo_id: int, key: str) -> dict | None:
        with self.db.connect() as db:
            row = db.execute("SELECT result FROM analyses WHERE photo_id=? AND cache_key=?", (photo_id, key)).fetchone()
            return json.loads(row[0]) if row else None

    def save_analysis(self, photo_id: int, key: str, result: dict) -> None:
        with self.db.connect() as db:
            # Keep the current result only; settings changes cannot grow the database indefinitely.
            db.execute("DELETE FROM analyses WHERE photo_id=?", (photo_id,))
            db.execute("INSERT INTO analyses(photo_id,cache_key,result) VALUES(?,?,?)", (photo_id, key, json.dumps(result, allow_nan=False)))
            db.execute("UPDATE photos SET quality=?,issues=? WHERE id=?", (result["quality"]["score"], " | ".join(result["quality"]["issues"]), photo_id))

    def latest_analysis(self, photo_id: int) -> dict | None:
        with self.db.connect() as db:
            row = db.execute("SELECT result FROM analyses WHERE photo_id=? ORDER BY created DESC LIMIT 1", (photo_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def recipe(self, photo_id: int) -> dict:
        with self.db.connect() as db:
            row = db.execute("SELECT parameters FROM recipes WHERE photo_id=?", (photo_id,)).fetchone()
            return json.loads(row[0]) if row else {}

    def save_recipe(self, photo_id: int, parameters: dict) -> None:
        with self.db.connect() as db:
            db.execute("INSERT OR REPLACE INTO recipes(photo_id,parameters) VALUES(?,?)", (photo_id, json.dumps(parameters)))

    def save_preset(self, name: str, parameters: dict) -> None:
        if not name.strip():
            raise ValueError("Enter a preset name.")
        with self.db.connect() as db:
            db.execute("INSERT OR REPLACE INTO presets(name,parameters) VALUES(?,?)", (name.strip(), json.dumps(parameters)))

    def presets(self) -> dict[str, dict]:
        with self.db.connect() as db:
            return {row[0]: json.loads(row[1]) for row in db.execute("SELECT name,parameters FROM presets ORDER BY name")}

    def clear_analysis(self) -> None:
        with self.db.connect() as db:
            db.execute("DELETE FROM analyses")
            db.execute("UPDATE photos SET quality=NULL,issues=''")
