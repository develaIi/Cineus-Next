import hashlib
import io
import json
import os
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from PIL import Image, ImageOps
from sqlalchemy import URL, create_engine, event

from .domain import Art, Entry, norm, now, similar, uid

base = Path(sys.executable).parent
portable = (base / "portable.flag").exists()
root = Path(
    os.environ.get("CINEUS_HOME")
    or (
        base / "Data"
        if portable
        else Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "CineusNext"
    )
)
images = root / "images"
for p in (images, root / "backups", root / "tmp"):
    p.mkdir(parents=True, exist_ok=True)
db = root / "catalog.db"
engine = create_engine(URL.create("sqlite", database=str(db)), connect_args={"timeout": 30})
mutex = threading.RLock()


@event.listens_for(engine, "connect")
def setup(c, _):
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA trusted_schema=OFF")
    c.create_function("similar", 2, similar, deterministic=True)
    c.create_function("fold", 1, str.casefold, deterministic=True)


def copy_db(dst):
    with closing(sqlite3.connect(db)) as src, closing(sqlite3.connect(dst)) as out:
        src.backup(out)
        if out.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("integrity")


def init():
    if db.exists() and db.stat().st_size:
        with closing(sqlite3.connect(db)) as c:
            if c.execute("pragma user_version").fetchone()[0] != 1:
                copy_db(root / "backups" / f"prior-{uid()}.db")
    with engine.begin() as conn:
        conn.exec_driver_sql("pragma journal_mode=WAL")
        cfg = Config()
        cfg.set_main_option(
            "script_location", str(Path(__file__).parent / "migrations").replace("%", "%%")
        )
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.exec_driver_sql("pragma user_version=1")
    for file in (root / "tmp").iterdir():
        if file.is_file():
            file.unlink(missing_ok=True)
    with tx() as c:
        c.execute("update job set state='interrupted' where state='running'")
        cutoff = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        c.execute("delete from change_log where stamp<?", (cutoff,))
        for row in c.execute("select id from title where deleted<?", (cutoff,)).fetchall():
            erase(c, row[0])


@contextmanager
def tx():
    with mutex, engine.begin() as con:
        c = con.connection.driver_connection
        c.execute("begin immediate")
        yield c


def get(c, i):
    row = c.execute("select payload from title where id=?", (i,)).fetchone()
    if not row:
        raise ValueError("missing")
    return Entry.model_validate_json(row[0])


def erase(c, i):
    c.execute("delete from search_index where rowid=(select rowid from title where id=?)", (i,))
    c.execute("delete from title where id=?", (i,))


links = {
    "genres": "genre",
    "tags": "tag",
    "countries": "country",
    "collections": "collection",
    "cast": "person",
    "director": "person",
}


def put(c, x):
    Entry.model_validate(x.model_dump())
    erase(c, x.id)
    words = norm(" ".join([x.name, x.original, *x.cast, *x.director, *x.tags]))
    row = c.execute(
        "insert into title values(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            x.id,
            x.kind,
            x.name,
            x.year,
            str(x.premiere or ""),
            x.runtime,
            x.ongoing,
            x.added,
            x.deleted,
            x.poster,
            words,
            x.model_dump_json(),
        ),
    )
    c.execute(
        "insert into search_index(rowid,id,words) values(?,?,?)", (row.lastrowid, x.id, words)
    )
    c.execute(
        "insert into user_state values(?,?,?,?,?,?)",
        (x.id, x.status, x.score, x.notes, x.hidden, x.notify),
    )

    def many(t, rows):
        rows = [(x.id, *r) for r in rows]
        if rows:
            c.executemany(f"insert into {t} values(" + ",".join("?" * len(rows[0])) + ")", rows)

    if not x.deleted:
        many("external_id", x.external.items())
    many(
        "title_text",
        [
            ("und", x.sources.get("name", "manual"), x.name, x.description),
            ("original", x.sources.get("original", "manual"), x.original, ""),
        ],
    )
    many("field_source", [(k, v, v == "manual") for k, v in x.sources.items()])
    many("season", [(n, x.seasons.get(str(n))) for n in {e.season for e in x.episodes}])
    many(
        "episode",
        [
            (e.key, e.name, str(e.air or ""), e.runtime, e.special, e.score, e.season)
            for e in x.episodes
        ],
    )
    many("viewing", [(e.id, str(e.day), e.episode or None, e.inferred) for e in x.events])
    many(
        "image",
        [(a.hash, a.width, a.height, a.language, a.source, a.hash == x.poster) for a in x.art],
    )
    many("relation", [(s,) for s in x.related])
    for k, t in links.items():
        values = set(getattr(x, k))
        c.executemany(f"insert or ignore into {t} values(?)", [(v,) for v in values])
        many("link_" + t, [(v, k) for v in values])


def commit(c, items, remove=(), tick=None, preferences=None):
    ids = list(dict.fromkeys([*remove, *[x.id for x in items]]))
    before = {
        i: next((r[0] for r in c.execute("select payload from title where id=?", (i,))), None)
        for i in ids
    }
    if not ids:
        return
    if preferences:
        previous = prefs(c)
        before[":preferences"] = {k: previous.get(k, {}) for k in preferences}
        c.executemany(
            "insert or replace into preference values(?,?)",
            [(k, json.dumps(v)) for k, v in preferences.items()],
        )
    c.execute(
        "insert into change_log(stamp,before) values(?,?)",
        (now(), json.dumps(before, ensure_ascii=False)),
    )
    for i in ids:
        if before[i]:
            erase(c, i)
    for j, x in enumerate(items):
        if tick:
            tick(j, len(items))
        put(c, x)


def undo(c):
    row = c.execute("select seq,before from change_log order by seq desc limit 1").fetchone()
    if not row:
        raise ValueError("empty")
    old = json.loads(row[1])
    for k, v in old.pop(":preferences", {}).items():
        c.execute("insert or replace into preference values(?,?)", (k, json.dumps(v)))
    for i in old:
        erase(c, i)
    for v in old.values():
        if v:
            put(c, Entry.model_validate_json(v))
    c.execute("delete from change_log where seq=?", (row[0],))


def prefs(c):
    return {k: json.loads(v) for k, v in c.execute("select * from preference")}


thumbs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cineus-thumbnail")


def picture(data: bytes, source="manual", lang="") -> Art:
    if len(data) > 16 * 1024**2:
        raise ValueError("size")
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as im:
        if im.width * im.height > 24000000:
            raise ValueError("pixels")
        out = ImageOps.exif_transpose(im).convert("RGB")
        buf = io.BytesIO()
        out.save(buf, "WEBP", quality=92)
        raw = buf.getvalue()
        h = hashlib.sha256(raw).hexdigest()
        if not (images / h).exists():
            tmp = root / "tmp" / uid()
            tmp.write_bytes(raw)
            tmp.replace(images / h)
            thumbs.submit(thumbnail, h)
        return Art(hash=h, source=source, language=lang, width=out.width, height=out.height)


def thumbnail(h):
    thumb = images / (h + ".small")
    if not thumb.exists():
        with Image.open(images / h) as im:
            im.thumbnail((400, 600))
            tmp = root / "tmp" / uid()
            im.save(tmp, "WEBP")
            tmp.replace(thumb)
    return thumb
