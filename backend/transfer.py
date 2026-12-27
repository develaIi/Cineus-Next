import csv
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import date
from pathlib import Path

from openpyxl import load_workbook

from .domain import Entry, Episode, Event, fields, norm
from .storage import copy_db, db, images, links, mutex, picture, root


def space(path, n):
    if shutil.disk_usage(path).free < n + 16 * 1024**2:
        raise ValueError("space")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def backup(dest):
    with mutex, tempfile.TemporaryDirectory(dir=root / "tmp") as tmp:
        catalog = Path(tmp) / "catalog.db"
        space(root, db.stat().st_size * 2)
        copy_db(catalog)
        with closing(sqlite3.connect(catalog)) as c:
            files = {"catalog.db": catalog} | {
                "images/" + h: images / h for (h,) in c.execute("select distinct hash from image")
            }
            c.execute("delete from change_log")
            c.execute("delete from job")
            c.commit()
            c.execute("vacuum")
        space(dest.parent, sum(f.stat().st_size for f in files.values()))
        out = dest.with_suffix(".partial")
        try:
            with zipfile.ZipFile(out, "w", allowZip64=True) as z:
                for name, file in files.items():
                    z.write(file, name)
                z.writestr(
                    "manifest.json",
                    json.dumps({"schema": 1, "sha256": {k: digest(f) for k, f in files.items()}}),
                )
            out.replace(dest)
        finally:
            out.unlink(missing_ok=True)
    return dest


def safe(z):
    total = 0
    names = set()
    for m in z.infolist():
        n = m.filename
        if (
            n in names
            or ".." in n.split("/")
            or "\\" in n
            or ":" in n
            or n.startswith("/")
            or m.file_size > max(1024**2, m.compress_size * 300)
        ):
            raise ValueError("archive")
        total += m.file_size
        names.add(n)
    space(root, total * 2)
    return names


def restore(z, names):
    manifest = json.loads(z.read("manifest.json"))
    sums = manifest["sha256"]
    if manifest["schema"] != 1 or set(sums) != names - {"manifest.json"}:
        raise ValueError("manifest")
    with tempfile.TemporaryDirectory(dir=root / "tmp") as temp:
        for name, h in sums.items():
            if name != "catalog.db" and (
                not re.fullmatch("images/[0-9a-f]{64}", name) or h != name[7:]
            ):
                raise ValueError("archive")
            file = Path(temp) / Path(name).name
            with z.open(name) as a, file.open("wb") as b:
                shutil.copyfileobj(a, b)
            if digest(file) != h:
                raise ValueError("checksum")
        with closing(
            sqlite3.connect((Path(temp) / "catalog.db").as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as c:
            c.execute("pragma trusted_schema=off")
            if (
                c.execute("pragma user_version").fetchone()[0] != 1
                or c.execute("pragma integrity_check").fetchone()[0] != "ok"
            ):
                raise ValueError("integrity")
            items = [
                Entry.model_validate_json(r[0]) for r in c.execute("select payload from title")
            ]
            settings = {
                k: json.loads(v)
                for k, v in c.execute(
                    "select key,value from preference where key in ('smart','priority')"
                )
            }
        for x in items:
            for a in x.art:
                if "images/" + a.hash not in sums:
                    raise ValueError("image")
                path = Path(temp) / a.hash
                if path.exists():
                    from PIL import Image

                    with Image.open(path, formats=["WEBP"]) as im:
                        if im.width * im.height > 24000000:
                            raise ValueError("pixels")
                        im.verify()
                    path.replace(images / a.hash)
        return items, settings


def export_csv(c, path):
    keys = [
        "name",
        "original",
        "kind",
        "year",
        "status",
        "score",
        "runtime",
        "description",
        "notes",
        *links,
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(keys)
        for (raw,) in c.execute("select payload from title where deleted is null"):
            d = json.loads(raw)

            def cell(v):
                s = ", ".join(v) if isinstance(v, list) else str(v or "")
                return (
                    "'" + s
                    if s.lstrip().startswith(("=", "+", "-", "@"))
                    or s.startswith(("\t", "\r", "\n"))
                    else s
                )

            w.writerow([cell(d[k]) for k in keys])
    return path


def rows_to_items(rows, mapping, warnings, z=None):
    result = []
    for i, raw in enumerate(rows, 1):
        d = {**raw, **{k: raw.get(v) for k, v in mapping.items() if v}}
        try:
            if "events" in d and "sources" in d:
                x = Entry.model_validate(d)
                if x.art and not all((images / a.hash).exists() for a in x.art):
                    warnings.append(f"{i} · poster")
                    x.art = []
                    x.poster = None
                result.append(x)
                continue

            def val(*keys):
                return next((d[k] for k in keys if d.get(k) not in ("", None)), None)

            def array(k):
                v = d.get(k) or []
                return (
                    v
                    if isinstance(v, list)
                    else [s.strip() for s in re.split("[,;]", str(v)) if s.strip()]
                )

            status = val("status", "Статус") or "planned"
            status = {
                "waiting": "watched",
                "Просмотрено": "watched",
                "Смотрю": "watching",
                "В планах": "planned",
                "Отложено": "paused",
                "Брошено": "dropped",
            }.get(status, status)
            kind = val("kind", "Тип") or "movie"
            kind = {"Фильм": "movie", "Сериал": "tv", "Аниме": "anime", "series": "tv"}.get(
                kind, kind
            )
            x = Entry(
                name=val("name", "title_ru", "title", "Название", "Title"),
                original=val("original", "original_title", "title") or "",
                kind=kind,
                status=status,
                year=val("year", "Год") or 0,
                runtime=val("runtime") or 0,
                score=val("score", "rating", "Оценка"),
                description=val("description_ru", "description") or "",
                notes=val("notes") or "",
                premiere=val("premiere"),
                **{k: array(k) for k in links},
            )
            x.sources = {k: "manual" for k in fields if getattr(x, k)}
            if d.get("source_id") and d.get("source"):
                p = {
                    "tmdb": "TMDB",
                    "shikimori": "Shikimori",
                    "kp": "Kinopoisk",
                    "tvmaze": "TVmaze",
                }.get(d["source"], d["source"])
                source_id = str(d["source_id"])
                if p == "TMDB" and source_id.isdigit():
                    source_id = ("movie/" if kind == "movie" else "tv/") + source_id
                x.external = {p: source_id}
            if d.get("added"):
                x.added = str(d["added"])
            for s in d.get("seasons") or []:
                for e in s["episodes"]:
                    ep = Episode(
                        season=s["number"],
                        number=e["number"],
                        name=e.get("title_ru") or e.get("title") or "",
                        air=e.get("air_date") or None,
                        runtime=e.get("runtime") or 0,
                        score=e.get("rating"),
                        special=s["number"] == 0,
                    )
                    x.episodes.append(ep)
                    if e.get("watched"):
                        x.events.append(Event(day=date.today(), episode=ep.key, inferred=True))
            if status == "watched" and not x.episodes:
                x.events.append(Event(day=date.today(), inferred=True))
            if d.get("poster"):
                try:
                    path = "covers/" + Path(d["poster"]).name
                    if not z or z.getinfo(path).file_size > 16 * 1024**2:
                        raise ValueError()
                    art = picture(z.read(path))
                    x.art = [art]
                    x.poster = art.hash
                except Exception:
                    warnings.append(f"{i} · poster")
            omitted = [
                k
                for k in [
                    "relations",
                    "release",
                    "links",
                    "staged",
                    "poster_url",
                    "description" if d.get("description_ru") else "",
                ]
                if d.get(k)
            ]
            if omitted:
                warnings.append(f"{i} · " + ", ".join(omitted))
            result.append(Entry.model_validate(x.model_dump()))
        except Exception:
            warnings.append(f"{i} · invalid")
    return result


def read(path, mapping):
    warnings = []
    settings = {}
    rows = []
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            names = safe(z)
            if "manifest.json" in names:
                items, settings = restore(z, names)
                return items, [], warnings, settings
            rows = json.loads(z.read("library.json"))["media"]
            warnings.append("settings, notifications, dates")
            return rows_to_items(rows, mapping, warnings, z), [], warnings, settings
    if path.suffix == ".xlsx":
        with zipfile.ZipFile(path) as z:
            safe(z)
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            if "Payload" in wb.sheetnames and "Covers" in wb.sheetnames:
                import base64
                from collections import defaultdict

                payloads = defaultdict(list)
                covers = defaultdict(list)
                for sheet, target in [("Payload", payloads), ("Covers", covers)]:
                    for ident, idx, part in wb[sheet].iter_rows(min_row=2, values_only=True):
                        target[ident].append((int(idx), part))
                for ident, parts in payloads.items():
                    row = json.loads("".join(v for _, v in sorted(parts)))
                    if ident in covers:
                        row["poster"] = ""
                        row["_legacy"] = covers[ident]
                    rows.append(row)

                class Covers:
                    def getinfo(self, name):
                        return type("Info", (), {"file_size": len(self.read(name))})

                    def read(self, name):
                        return base64.b64decode(
                            "".join(v for _, v in sorted(covers[name[7:]])), validate=True
                        )

                for row in rows:
                    if "_legacy" in row:
                        row["poster"] = row["id"]
                return rows_to_items(rows, mapping, warnings, Covers()), [], warnings, settings
            it = wb.active.values
            keys = list(map(str, next(it)))
            rows = [dict(zip(keys, r)) for r in it if any(r)]
        finally:
            wb.close()
    elif path.suffix == ".json":
        data = json.loads(path.read_text("utf-8-sig"))
        rows = data if isinstance(data, list) else data["media"]
    elif path.suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            rows = list(csv.DictReader(f, dialect=dialect))
    else:
        raise ValueError("format")
    return rows_to_items(rows, mapping, warnings), list(rows[0]) if rows else [], warnings, settings


def conflicts(c, items, replace=False):
    ids = set()
    names = set()
    external = set()
    bad = []
    if not replace:
        for i, name, kind, year, deleted in c.execute(
            "select id,name,kind,year,deleted from title"
        ):
            ids.add(i)
            if not deleted:
                names.add((norm(name), kind, year))
        external.update(c.execute("select provider,value from external_id"))
    good = []
    for x in items:
        k = (norm(x.name), x.kind, x.year)
        if x.id in ids or (
            not x.deleted and (set(x.external.items()) & external or (not replace and k in names))
        ):
            bad.append(x.name)
            continue
        good.append(x)
        ids.add(x.id)
        if not x.deleted:
            names.add(k)
            external.update(x.external.items())
    return good, bad
