import asyncio
import ipaddress
import random
import re
import socket
import ssl
import time
from collections import OrderedDict, defaultdict
from urllib.parse import urlsplit

import httpx
import keyring
from httpcore._backends.auto import AutoBackend

from .domain import Entry, Episode, fields
from .storage import picture

hosts = {
    "TMDB": ("api.themoviedb.org", "image.tmdb.org"),
    "Kinopoisk": ("kinopoiskapiunofficial.tech", "kinopoiskapiunofficial.tech"),
    "TVmaze": ("api.tvmaze.com", "static.tvmaze.com"),
    "Shikimori": ("shikimori.io", "shikimori.io"),
}
allowed = {h for pair in hosts.values() for h in pair} | {
    "shikimori.io",
    "desu.shikimori.one",
    "nyaa.shikimori.one",
    "dere.shikimori.one",
    "kawai.shikimori.one",
    "shiki.one",
    "avatars.mds.yandex.net",
    "st.kp.yandex.net",
}


class Problem(ValueError):
    pass


def key(name):
    try:
        return keyring.get_password("CineusNext", name) or ""
    except Exception:
        return ""


def secure(host):
    if host not in allowed:
        raise Problem("host")


async def resolve(host, doh=False):
    secure(host)
    try:
        if doh:
            async with httpx.AsyncClient(trust_env=False, timeout=6) as cl:
                r = await cl.get("https://dns.google/resolve", params={"name": host, "type": "A"})
                ips = [a["data"] for a in r.json().get("Answer", []) if a["type"] == 1]
        else:
            ips = [
                a[4][0]
                for a in await asyncio.wait_for(
                    asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM), 7
                )
            ]
    except Exception:
        raise Problem("dns") from None
    if not ips:
        raise Problem("dns")
    if any(not ipaddress.ip_address(i).is_global for i in ips):
        raise Problem("dns_block")
    return sorted(ips, key=lambda i: ":" in i)[0]


class PublicNetwork(AutoBackend):
    doh = False

    async def connect_tcp(self, host, port, **kw):
        return await super().connect_tcp(await resolve(host, self.doh), port, **kw)


class Network:
    def __init__(self):
        self.clients = {}
        self.cache = OrderedDict()
        self.locks = defaultdict(asyncio.Lock)
        self.next = defaultdict(float)
        self.fail = defaultdict(int)
        self.until = defaultdict(float)

    async def fetch(self, p, url, opts, params=None, image=False, check=False):
        u = urlsplit(url)
        secure(u.hostname)
        if u.scheme != "https" or u.port not in (443, None) or u.username:
            raise Problem("host")
        mode = opts.get("mode", "system")
        doh = opts.get("doh", False)
        proxy = key("proxy") if mode == "proxy" else None
        if mode == "proxy" and not proxy:
            raise Problem("proxy")
        ident = (mode, doh, proxy)
        if ident not in self.clients:
            tr = httpx.AsyncHTTPTransport(trust_env=False)
            backend = PublicNetwork()
            backend.doh = doh
            tr._pool._network_backend = backend
            self.clients[ident] = httpx.AsyncClient(
                timeout=12,
                proxy=proxy,
                trust_env=mode == "system" and not doh,
                transport=tr if mode == "direct" or (doh and not proxy) else None,
            )
        client = self.clients[ident]
        if proxy or (mode == "system" and not doh):
            try:
                await resolve(u.hostname, doh)
            except Problem as ex:
                from urllib.request import getproxies

                if str(ex) != "dns" or not (proxy or getproxies().get("https")):
                    raise
        headers = {"User-Agent": "CineusNext/0.1"}
        if not image and p in ("TMDB", "Kinopoisk"):
            token = key(p)
            if not token:
                raise Problem("key")
            if p == "TMDB":
                headers["Authorization"] = "Bearer " + token
            else:
                headers["X-API-KEY"] = token
        cachekey = (url, str(params))
        cached = self.cache.get(cachekey)
        if cached and not check:
            if cached[0] > time.monotonic():
                return cached[1]
            if cached[2]:
                headers["If-None-Match"] = cached[2]
        if not check and self.until[p] > time.monotonic():
            raise Problem("cooldown")
        reason = "tcp"
        for i in range(3):
            delay = 0.0
            async with self.locks[p]:
                await asyncio.sleep(max(0, self.next[p] - time.monotonic()))
                self.next[p] = time.monotonic() + {
                    "Shikimori": 0.75,
                    "TVmaze": 0.55,
                    "Kinopoisk": 0.25,
                }.get(p, 0.15)
            try:
                async with client.stream("GET", url, params=params, headers=headers) as res:
                    status = res.status_code
                    if status == 304 and cached:
                        self.cache[cachekey] = (time.monotonic() + 900, cached[1], cached[2])
                        return cached[1]
                    if status in (401, 403):
                        raise Problem("key" if not image else "http")
                    if status == 429 or status >= 500:
                        reason = "quota" if status == 429 else "http"
                        retry = res.headers.get("retry-after", "")
                        if retry.isdigit():
                            delay = float(retry)
                        elif retry:
                            from email.utils import parsedate_to_datetime

                            try:
                                delay = max(
                                    0.0, parsedate_to_datetime(retry).timestamp() - time.time()
                                )
                            except (ValueError, TypeError):
                                delay = 0.0
                        if delay > 15:
                            self.until[p] = time.monotonic() + delay
                            raise Problem(reason)
                    elif status != 200:
                        raise Problem("http")
                    else:
                        raw = bytearray()
                        async for part in res.aiter_bytes(65536):
                            raw.extend(part)
                            if len(raw) > 16 * 1024**2:
                                raise Problem("size")
                        self.fail[p] = 0
                        if image:
                            return bytes(raw)
                        data = httpx.Response(200, content=bytes(raw)).json()
                        if len(raw) < 512000:
                            self.cache[cachekey] = (
                                time.monotonic() + 900,
                                data,
                                res.headers.get("etag"),
                            )
                            if len(self.cache) > 80:
                                self.cache.popitem(last=False)
                        return data
            except httpx.ProxyError:
                raise Problem("proxy") from None
            except httpx.TransportError as e:
                if "SSL" in str(e) or "CERTIFICATE" in str(e):
                    raise Problem("tls") from None
                reason = "proxy" if proxy else "tcp"
            if i < 2:
                await asyncio.sleep(max(delay, 2**i + random.random()))
        self.fail[p] += 1
        if self.fail[p] >= 3:
            self.until[p] = time.monotonic() + 90
        raise Problem(reason)


net = Network()


def clean(s):
    return re.sub(r"<[^>]+>|\[/?\w+[^\]]*\]", "", s or "").strip()


def dateval(d):
    return d if d and re.fullmatch(r"\d{4}-\d\d-\d\d", d) else None


def parse(p, r):
    if (
        r.get("adult")
        or r.get("rating") in ("rx", "r_plus")
        or r.get("ratingAgeLimits") == "age18"
        or r.get("isCensored")
        or re.search(r"(?i)hentai|pornograph|хентай|эротика|adult", str(r.get("genres", [])))
    ):
        return None
    kind = "tv"
    runtime = r.get("runtime") or 0
    genres = r.get("genres") or []
    countries = []
    ongoing = False
    if p == "TVmaze":
        name = r["name"]
        day = r.get("premiered")
        desc = r.get("summary")
        url = (r.get("image") or {}).get("original")
        ident = r["id"]
        ongoing = r.get("status") == "Running"
        country = ((r.get("network") or {}).get("country") or {}).get("code")
        countries = [country] if country else []
    elif p == "TMDB":
        kind = r.get("media_type") or ("movie" if "title" in r else "tv")
        if kind not in ("movie", "tv"):
            return None
        name = r.get("title") or r.get("name")
        day = r.get("release_date") or r.get("first_air_date")
        desc = r.get("overview")
        url = "https://image.tmdb.org/t/p/w780" + r["poster_path"] if r.get("poster_path") else None
        ident = kind + "/" + str(r["id"])
        genres = [g["name"] for g in genres]
        countries = r.get("origin_country", [])
        ongoing = r.get("in_production", False)
    elif p == "Kinopoisk":
        name = r.get("nameRu") or r.get("nameEn") or r.get("nameOriginal")
        day = r.get("startDate")
        desc = r.get("description")
        url = r.get("posterUrl")
        ident = r["kinopoiskId"]
        kind = (
            "tv"
            if r.get("serial") or r.get("type") in ["TV_SERIES", "MINI_SERIES", "TV_SHOW"]
            else "movie"
        )
        runtime = r.get("filmLength") or 0
        genres = [g["genre"] for g in genres]
        countries = [g["country"] for g in r.get("countries", [])]
        ongoing = bool(r.get("ongoing"))
    else:
        kind = "anime"
        name = r.get("russian") or r["name"]
        day = r.get("aired_on")
        desc = r.get("description")
        url = (r.get("image") or {}).get("original")
        ident = r["id"]
        runtime = r.get("duration") or 0
        genres = [g.get("russian") or g["name"] for g in genres]
        countries = ["JP"]
        ongoing = r.get("status") == "ongoing"
        if url and url.startswith("/"):
            url = "https://shikimori.io" + url
    if not name:
        return None
    x = Entry(
        name=name,
        kind=kind,
        original=r.get("original_title")
        or r.get("original_name")
        or r.get("nameOriginal")
        or r.get("name")
        or "",
        premiere=dateval(day),
        year=r.get("year") or int((day or "0000")[:4]),
        description=clean(desc),
        genres=genres,
        countries=countries,
        runtime=runtime,
        ongoing=ongoing,
        external={p: str(ident)},
        sources={k: p for k in fields},
    )
    return x, [(url, "")] if url else []


class Provider:
    capabilities = {
        "TMDB": {"search", "details", "episodes", "images"},
        "TVmaze": {"search", "details", "episodes", "images"},
        "Kinopoisk": {"search", "details", "episodes", "images", "relations"},
        "Shikimori": {"search", "details", "episodes", "images", "relations"},
    }

    def __init__(self, p, opts):
        self.p = p
        self.opts = opts
        self.base = (
            "https://"
            + hosts[p][0]
            + {"TMDB": "/3", "Shikimori": "/api", "TVmaze": "", "Kinopoisk": "/api/v2.2"}[p]
        )
        self.lang = opts.get("lang", "ru")

    async def request(self, path, **params):
        if self.p == "TMDB":
            params.setdefault("language", self.lang)
        return await net.fetch(self.p, self.base + path, self.opts, params)

    async def search(self, q):
        p = self.p
        if q.startswith("https://"):
            u = urlsplit(q)
            pattern = {
                "TVmaze": ("tvmaze.com", r"/shows/(\d+)"),
                "TMDB": ("themoviedb.org", r"/(movie/\d+|tv/\d+)"),
                "Shikimori": ("shikimori.one", r"/animes/[a-z]?(\d+)"),
                "Kinopoisk": ("kinopoisk.ru", r"/(?:film|series)/(\d+)"),
            }[p]
            m = re.match(pattern[1], u.path)
            if (
                not m
                or (u.hostname or "").removeprefix("www.").replace("shikimori.io", "shikimori.one")
                != pattern[0]
            ):
                return []
            return [await self.details(m[1])]
        if p == "TVmaze":
            rows = [r["show"] for r in await self.request("/search/shows", q=q)]
        elif p == "TMDB":
            rows = (await self.request("/search/multi", query=q, include_adult="false"))["results"]
        elif p == "Kinopoisk":
            rows = (await self.request("/films", keyword=q))["items"]
        else:
            rows = await self.request("/animes", search=q, limit=12, censored="true")
        return [v for r in rows if (v := parse(p, r))]

    def path(self, i):
        if not re.fullmatch(r"(?:movie/|tv/)?\d+", i):
            raise Problem("id")
        return {"TVmaze": "/shows/", "TMDB": "/", "Kinopoisk": "/films/", "Shikimori": "/animes/"}[
            self.p
        ] + i

    async def details(self, i):
        p = self.p
        raw = await self.request(
            self.path(i), **({"append_to_response": "credits"} if p == "TMDB" else {})
        )
        item = parse(p, raw)
        if not item:
            raise Problem("restricted")
        x, urls = item
        if p == "TMDB":
            x.cast = [a["name"] for a in raw["credits"]["cast"][:30]]
            x.director = [a["name"] for a in raw["credits"]["crew"] if a["job"] == "Director"]
        if x.kind != "movie":
            x.episodes = await self.episodes(i, raw)
        return x, urls

    async def episodes(self, i, r):
        path = self.path(i)
        p = self.p
        if p == "TVmaze":
            rows = await self.request(path + "/episodes", specials=1)
        elif p == "Kinopoisk":
            rows = [
                e | {"season": s["number"]}
                for s in (await self.request(path + "/seasons"))["items"]
                for e in s["episodes"]
            ]
        elif p == "TMDB":
            rows = []
            for s in r.get("seasons", []):
                rows.extend(
                    (await self.request(path + "/season/" + str(s["season_number"])))["episodes"]
                )
        else:
            return [
                Episode(season=1, number=n + 1)
                for n in range(r.get("episodes") or r.get("episodes_aired") or 0)
            ]
        out = {}
        for a in rows:
            n = a.get("episode_number") or a.get("number") or a["id"]
            e = Episode(
                season=a.get("season_number", a.get("season") or 0),
                number=n,
                special=a.get("type") in ("significant_special", "insignificant_special")
                or a.get("season_number") == 0,
                name=a.get("name") or a.get("nameRu") or "",
                air=dateval(a.get("air_date") or a.get("airdate") or a.get("releaseDate")),
                runtime=a.get("runtime") or 0,
            )
            out[e.key] = e
        return list(out.values())

    async def images(self, i):
        path = self.path(i)
        if self.p == "TMDB":
            return [
                ("https://image.tmdb.org/t/p/w780" + a["file_path"], a.get("iso_639_1") or "")
                for a in (
                    await self.request(path + "/images", include_image_language="ru,en,null")
                )["posters"][:12]
            ]
        if self.p == "TVmaze":
            return [
                (a["resolutions"]["original"]["url"], "")
                for a in await self.request(path + "/images")
                if a["type"] == "poster"
            ][:10]
        if self.p == "Kinopoisk":
            return [
                (a["imageUrl"], "")
                for a in (await self.request(path + "/images", type="POSTER"))["items"][:10]
            ]
        return (await self.details(i))[1]

    async def relations(self, i):
        if self.p == "Shikimori":
            return [
                r["relation"] + " · " + r["anime"]["name"]
                for r in await self.request(self.path(i) + "/related")
                if r.get("anime")
            ]
        if self.p == "Kinopoisk":
            self.path(i)
            return [
                r["relationType"] + " · " + (r.get("nameRu") or r.get("nameOriginal") or "")
                for r in await net.fetch(
                    self.p,
                    "https://kinopoiskapiunofficial.tech/api/v2.1/films/"
                    + i
                    + "/sequels_and_prequels",
                    self.opts,
                )
            ]
        return []

    async def art(self, url, lang):
        return await asyncio.to_thread(
            picture, await net.fetch(self.p, url, self.opts, image=True), self.p, lang
        )


async def diagnose(p, opts):
    report = {}
    for label, host in zip(("API", "Images"), hosts[p]):
        stage = "dns"
        try:
            from urllib.request import getproxies

            routed = opts.get("mode") == "proxy" or (
                opts.get("mode", "system") == "system" and getproxies().get("https")
            )
            if routed:
                if label == "API":
                    await Provider(p, opts).search("Orbit")
                else:
                    try:
                        await net.fetch(p, "https://" + host + "/", opts, image=True, check=True)
                    except Problem as ex:
                        if str(ex) != "http":
                            raise
                report[label] = "ok"
                continue
            ip = await resolve(host, opts.get("doh"))
            stage = "tcp"
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, 443), 5)
            try:
                stage = "tls"
                await w.start_tls(
                    ssl.create_default_context(), server_hostname=host, ssl_handshake_timeout=6
                )
            finally:
                w.close()
            stage = "http"
            if label == "API":
                await Provider(p, opts).search("Orbit")
            else:
                async with httpx.AsyncClient(timeout=6, trust_env=False) as cl:
                    await cl.head("https://" + host)
            stage = "ok"
        except Problem as e:
            stage = str(e)
        except Exception:
            pass
        report[label] = stage
    return report
