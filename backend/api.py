import asyncio
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Literal

import keyring
from fastapi import APIRouter, FastAPI, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .application import Card, Edit, Query, Release, calendar, catalog, change, stats
from .domain import Art, Entry, Hash, now, uid
from .network import Problem, Provider, diagnose, net
from .storage import get, images, init, picture, prefs, root, thumbnail, tx
from .tasks import launch, refresh, running, schedule
from .transfer import backup, conflicts, export_csv, read, space

secret = secrets.token_urlsafe(32)
host = "127.0.0.1"
log = logging.getLogger("cineus")
log.addHandler(
    RotatingFileHandler(root / "events.log", maxBytes=512000, backupCount=3, encoding="utf8")
)


def tray(on):
    if name := os.getenv("CINEUS_TRAY_FLAG"):
        if on:
            Path(name).touch()
        else:
            Path(name).unlink(missing_ok=True)


@asynccontextmanager
async def lifespan(app):
    init()
    tray(options()["tray"])
    task = asyncio.create_task(schedule())
    yield
    task.cancel()
    tray(False)
    for cl in net.clients.values():
        await cl.aclose()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
api = APIRouter(prefix="/api/v1")


def problem(code, status=400):
    log.warning(json.dumps({"at": now(), "code": code}))
    return JSONResponse(
        {"type": "urn:cineus:" + code, "status": status, "code": code, "title": code},
        status_code=status,
        media_type="application/problem+json",
    )


@app.exception_handler(RequestValidationError)
async def validation(req, e):
    return problem("input", 422)


@app.middleware("http")
async def guard(req: Request, call_next):
    h = req.headers
    if (
        h.get("host") != host
        or h.get("origin", "http://" + host) != "http://" + host
        or h.get("sec-fetch-site", "none") not in ("same-origin", "none")
    ):
        return problem("origin", 403)
    if req.url.path.startswith("/api/") and not secrets.compare_digest(
        h.get("x-session", ""), secret
    ):
        return problem("session", 401)
    try:
        r = await call_next(req)
    except Problem as e:
        return problem(str(e))
    except sqlite3.IntegrityError:
        return problem("duplicate", 409)
    except Exception as e:
        return problem(
            str(e)
            if str(e)
            in [
                "space",
                "checksum",
                "archive",
                "duplicate",
                "empty",
                "pixels",
                "size",
                "missing",
                "manifest",
                "integrity",
            ]
            else "input"
        )
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r


@api.get("/blank")
def blank() -> Entry:
    return Entry(name="…")


@api.post("/catalog")
def listing(f: Query) -> list[Card]:
    with tx() as c:
        return catalog(c, f)


@api.get("/entry")
def entry(i: str) -> Entry:
    with tx() as c:
        return get(c, i)


@api.post("/edit")
def edit(e: Edit) -> bool:
    with tx() as c:
        change(c, e)
    return True


@api.get("/calendar")
def dates() -> list[Release]:
    with tx() as c:
        return calendar(c)


@api.get("/stats")
def report(start: date, end: date) -> dict[str, dict[str, int]]:
    with tx() as c:
        return stats(c, start, end)


@api.get("/image")
def image(h: Hash, small: bool = True):
    return FileResponse(thumbnail(h) if small else images / h, media_type="image/webp")


@api.post("/poster")
async def poster(file: UploadFile) -> Art:
    return await asyncio.to_thread(picture, await file.read(16 * 1024**2 + 1))


class Options(BaseModel):
    lang: Literal["ru", "en"] = "ru"
    theme: Literal["dark", "light", "system"] = "dark"
    mode: Literal["system", "direct", "proxy"] = "system"
    doh: bool = False
    tray: bool = False
    auto: bool = False
    ready: bool = False
    folder: str = ""
    enabled: list[str] = ["TVmaze", "Shikimori"]
    smart: dict[str, Query] = {}
    priority: dict[str, dict[str, list[str]]] = {}


def options():
    with tx() as c:
        return Options.model_validate(prefs(c)).model_dump()


@api.get("/settings")
def settings() -> Options:
    return Options(**options())


@api.post("/configure")
def configure(o: Options) -> bool:
    if o.folder and not Path(o.folder).is_dir():
        raise ValueError()
    tray(o.tray)
    with tx() as c:
        c.executemany(
            "insert or replace into preference values(?,?)",
            [(k, json.dumps(v)) for k, v in o.model_dump().items()],
        )
    return True


@api.post("/credential")
def credential(p: Literal["TMDB", "Kinopoisk", "proxy"], value: dict[str, str]) -> bool:
    if (
        p == "proxy"
        and value["value"]
        and not value["value"].startswith(("http://", "https://", "socks5://"))
    ):
        raise Problem("proxy")
    try:
        keyring.set_password("CineusNext", p, value["value"])
    except Exception:
        raise Problem("vault") from None
    net.cache.clear()
    return True


Source = Literal["TMDB", "Kinopoisk", "TVmaze", "Shikimori"]


@api.get("/diagnose")
async def diagnostic(p: Source) -> dict[str, str]:
    return await diagnose(p, options())


class Result(BaseModel):
    entry: Entry
    images: list[tuple[str, str]]


@api.get("/search")
async def search(p: Source, q: str, details: bool = False) -> list[Result]:
    pr = Provider(p, options())
    pairs = [await pr.details(q)] if details else await pr.search(q)
    return [Result(entry=x, images=urls) for x, urls in pairs]


@api.get("/gallery")
async def gallery(p: Source, i: str) -> list[tuple[str, str]]:
    return await Provider(p, options()).images(i)


@api.get("/related")
async def related(p: Source, i: str) -> list[str]:
    return await Provider(p, options()).relations(i)


@api.post("/art")
async def art(p: Source, item: tuple[str, str]) -> Art:
    return await Provider(p, options()).art(*item)


@api.post("/refresh")
async def preview(ids: list[str]) -> list[Entry]:
    out = []
    o = options()
    for i in ids:
        out.append(await refresh(entry(i), o))
    return out


@api.post("/upload")
def upload(file: UploadFile) -> str:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".csv", ".xlsx", ".json", ".zip"):
        raise ValueError()
    space(root, file.size or 0)
    dest = root / "tmp" / (uid() + suffix)
    with dest.open("wb") as f:
        while chunk := file.file.read(1024**2):
            f.write(chunk)
    return dest.name


class Import(BaseModel):
    token: str
    mapping: dict[str, str] = {}
    replace: bool = False

    def file(self):
        import re

        if not re.fullmatch(r"[0-9a-f]{32}\.(csv|xlsx|json|zip)", self.token):
            raise ValueError()
        return root / "tmp" / self.token


class Preview(BaseModel):
    columns: list[str]
    examples: list[str]
    count: int
    warnings: list[str]
    conflicts: list[str]


@api.post("/preview")
def inspect(data: Import) -> Preview:
    items, columns, warnings, _ = read(data.file(), data.mapping)
    with tx() as c:
        good, bad = conflicts(c, items, data.replace)
    return Preview(
        columns=columns,
        examples=[x.name + " · " + x.status for x in good[:10]],
        count=len(good),
        warnings=warnings,
        conflicts=bad,
    )


@api.post("/import")
def apply(data: Import) -> str:
    return launch(data.file(), data.mapping, data.replace)


@api.post("/cancel")
async def cancel(i: str) -> bool:
    if i in running:
        running[i]["cancel"] = True
    return True


@api.get("/progress")
async def progress(i: str):
    async def stream():
        while True:
            state = running.get(i, {"state": "interrupted"})
            yield "data: " + json.dumps(state) + "\n\n"
            if state["state"] != "running":
                break
            await asyncio.sleep(0.2)

    return StreamingResponse(stream(), media_type="text/event-stream")


downloads: dict[str, tuple[Path, float]] = {}


@api.get("/export")
def export(fmt: Literal["zip", "csv", "json", "ics"]) -> str:
    name = uid()
    path = root / "tmp" / (name + "." + fmt)
    if fmt == "zip":
        backup(path)
    elif fmt == "csv":
        with tx() as c:
            export_csv(c, path)
    elif fmt == "json":
        with tx() as c, path.open("w", encoding="utf8") as f:
            f.write("[")
            for j, (raw,) in enumerate(c.execute("select payload from title")):
                f.write(("," if j else "") + raw)
            f.write("]")
    else:
        with path.open("w", encoding="utf8", newline="") as f:
            f.write("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Cineus Next//RU\r\n")
            for r in dates():
                title = (
                    r.label.replace("\n", " ")
                    .replace("\r", " ")
                    .replace(",", "\\,")
                    .replace(";", "\\;")
                )
                f.write(
                    f"BEGIN:VEVENT\r\nUID:{r.id}.{r.key}@cineus\r\nDTSTAMP:{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}\r\nDTSTART;VALUE=DATE:{r.day.replace('-', '')}\r\nSUMMARY:{title} {r.key}\r\nEND:VEVENT\r\n"
                )
            f.write("END:VCALENDAR\r\n")
    downloads[name] = (path, time.time() + 300)
    return name


@app.get("/download/{token}")
def download(token: str):
    from starlette.background import BackgroundTask

    path, expiry = downloads.pop(token)
    if time.time() > expiry:
        raise ValueError()
    return FileResponse(
        path,
        filename="Cineus-" + str(date.today()) + path.suffix,
        background=BackgroundTask(path.unlink),
    )


app.include_router(api)
app.mount(
    "/",
    StaticFiles(directory=Path(__file__).resolve().parents[1] / "dist", html=True, check_dir=False),
)
