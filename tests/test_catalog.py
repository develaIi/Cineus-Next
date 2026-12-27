import asyncio
import json
import zipfile
from datetime import date

import pytest
import skia
from fastapi.testclient import TestClient

from backend import api
from backend.application import Edit, Query, calendar, catalog, change, stats
from backend.domain import Entry, Episode, match, merge, norm, similar, watch
from backend.network import Problem, parse, resolve
from backend.storage import commit, get, picture, root, tx, undo
from backend.transfer import backup, export_csv, read, space


def png():
    surface = skia.Surface(90, 140)
    surface.getCanvas().clear(skia.ColorRED)
    return bytes(surface.makeImageSnapshot().encodeToData(skia.kPNG, 100))


@pytest.mark.parametrize("fmt", [skia.kPNG, skia.kJPEG, skia.kWEBP])
def test_posters(fmt):
    from backend.posters import decode, miniature

    surface = skia.Surface(1000, 1200)
    surface.getCanvas().clear(skia.ColorBLUE)
    data = bytes(surface.makeImageSnapshot().encodeToData(fmt, 90))
    a = picture(data)
    assert a.hash == picture(data).hash
    image = decode(miniature((root / "images" / a.hash).read_bytes()), stored=True)
    assert (image.width(), image.height()) == (400, 480)
    with pytest.raises(ValueError):
        decode(b"II*" + bytes(80))
    with pytest.raises(ValueError):
        decode(data[:15])


def test_domain():
    x = Entry(
        name="Орбита",
        kind="tv",
        episodes=[Episode(season=1, number=1)],
        sources={"name": "manual"},
        year=2000,
    )
    assert norm(x.name) == "orbita" and similar("orbta", "orbita")
    y = x.model_copy(deep=True)
    assert match(x, y) == 90
    y.year = 0
    assert match(x, y) == 55
    y.name = "Orbit"
    assert not match(x, y)
    x.external = y.external = {"TVmaze": "1"}
    assert match(x, y) == 100
    y.sources = {"name": "TVmaze", "runtime": "TVmaze"}
    y.runtime = 44
    y.episodes.append(Episode(season=1, number=2))
    watch(x, ["1.1"], date.today())
    z = merge(x, y)
    assert z.name == x.name and z.runtime == 44 and z.status == "watched" and len(z.episodes) == 2
    watch(z, ["1.1"], date.today(), True)
    assert len(merge(z, y, True).events) == 2
    with pytest.raises(ValueError):
        watch(x, ["1.2"], date.today())
    with pytest.raises(ValueError):
        Entry(name="t", poster="a" * 64)
    with pytest.raises(ValueError):
        Entry(name="t", deleted="y")
    with pytest.raises(ValueError):
        Entry(name="t", episodes=x.episodes * 2)
    with pytest.raises(ValueError):
        Entry(name="t", score=6.1)


def test_list(connection):
    c = connection
    x = Entry(name="Орбита", genres=["Drama"], score=9, cast=["Пётр"], premiere=date.today())
    y = Entry(
        name="Волна", genres=["Drama"], kind="tv", episodes=[Episode(season=1, number=1, score=7)]
    )
    commit(c, [x, y])
    assert catalog(c, Query(q="petr"))[0].name == x.name
    assert catalog(c, Query(suggest=True, sort="score"))[0].reason == "Drama"
    assert catalog(c, Query(score=7))[0].id == y.id
    assert catalog(c, Query(attr={"genres": "Dra"}))
    change(c, Edit(action="watch", ids=[y.id], keys=["1.1"]))
    assert stats(c, "2000", "2999")["summary"]["views"] == 1
    assert calendar(c)[0].id == x.id
    change(c, Edit(action="merge", ids=[x.id, y.id]))
    assert len(catalog(c, Query())) == 1
    undo(c)
    assert len(catalog(c, Query())) == 2
    change(c, Edit(action="delete", ids=[x.id]))
    assert get(c, x.id).deleted
    undo(c)
    assert not get(c, x.id).deleted


def test_archive(tmp_path):
    art = picture(png())
    x = Entry(name="=bad", poster=art.hash, art=[art])
    with tx() as c:
        commit(c, [x])
        assert "'=bad" in export_csv(c, tmp_path / "sample.csv").read_text("utf-8-sig")
    dest = backup(tmp_path / "a.zip")
    assert x in read(dest, {})[0]
    with zipfile.ZipFile(dest, "a") as z:
        z.writestr("../evil", "!")
    with pytest.raises(ValueError):
        read(dest, {})
    with pytest.raises(ValueError):
        space(root, 10**20)


def test_legacy(tmp_path):
    path = tmp_path / "legacy.zip"
    item = {
        "title_ru": "Тест",
        "kind": "anime",
        "status": "watching",
        "poster": "p.png",
        "rating": 8.5,
        "seasons": [{"number": 1, "episodes": [{"number": 1, "watched": True, "rating": 7}]}],
    }
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("library.json", json.dumps({"media": [item]}))
        z.writestr("covers/p.png", png())
    x = read(path, {})[0][0]
    assert x.events[0].episode == "1.1" and x.poster and x.score == 8.5 and x.episodes[0].score == 7
    path = tmp_path / "f.csv"
    path.write_text("foo,year\nMoon,2010\n")
    assert read(path, {"name": "foo"})[0][0].status == "planned"


def test_rollback():
    def interrupt(i, n):
        if i:
            raise InterruptedError()

    with pytest.raises(InterruptedError), tx() as c:
        commit(c, [Entry(name="A", id="abort"), Entry(name="B")], tick=interrupt)
    with tx() as c:
        assert not c.execute("select 1 from title where id='abort'").fetchone()


def test_network(monkeypatch):
    assert not parse("TMDB", {"adult": True})
    for p, v in [
        ("TMDB", {"id": 1, "title": "T"}),
        ("TVmaze", {"name": "T", "id": 1}),
        ("Shikimori", {"name": "T", "id": 1}),
        ("Kinopoisk", {"nameRu": "T", "kinopoiskId": 1}),
    ]:
        assert parse(p, v)[0].name == "T"

    async def run():
        async def fake(*args, **kw):
            return [(0, 0, 0, 0, ("127.0.0.1", 443))]

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake)
        with pytest.raises(Problem, match="dns_block"):
            await resolve("api.tvmaze.com")

    asyncio.run(run())


def test_origin():
    with TestClient(api.app, base_url="http://127.0.0.1") as client:
        path = "/api/v1/settings"
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"origin": "https://example.com"}).status_code == 403
        assert client.get(path, headers={"X-Session": api.secret}).json()["lang"] == "ru"


def test_crash(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys

    code = """
import os
from backend.storage import init,tx,commit
from backend.domain import Entry
init()
with tx() as c:commit(c,[Entry(name='First')])
def kill(i,total):
 if i==1:os._exit(73)
with tx() as c:commit(c,[Entry(name='Next'),Entry(name='Last')],tick=kill)
"""
    result = subprocess.run(
        [sys.executable, "-c", code], env=dict(os.environ, CINEUS_HOME=str(tmp_path))
    )
    assert result.returncode == 73
    with sqlite3.connect(tmp_path / "catalog.db") as c:
        assert c.execute("pragma integrity_check").fetchone() == ("ok",)
        assert c.execute("select name from title").fetchall() == [("First",)]
    c.close()


def test_transient(monkeypatch):
    import httpx

    import backend.network as net
    from backend.network import Network

    async def no_wait(_):
        pass

    monkeypatch.setattr(net.asyncio, "sleep", no_wait)

    async def run():
        for code in (429, 503, 0):
            events = []

            def handler(request):
                events.append(code)
                if len(events) == 1:
                    if not code:
                        raise httpx.ReadTimeout("timeout")
                    return httpx.Response(code, headers={"Retry-After": "1"})
                return httpx.Response(200, json={"name": "ok"})

            n = Network()
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                n.clients["direct", False, None] = client
                for _ in range(2):
                    assert await n.fetch(
                        "TVmaze", "https://api.tvmaze.com/test", {"mode": "direct"}
                    ) == {"name": "ok"}
                assert len(events) == 2

    asyncio.run(run())
