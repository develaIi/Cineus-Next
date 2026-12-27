import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel as Model
from pydantic import ConfigDict, Field, model_validator
from rapidfuzz.fuzz import ratio
from text_unidecode import unidecode


class BaseModel(Model):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


Score = Annotated[float, Field(ge=1, le=10, multiple_of=0.5)]
Kind = Literal["movie", "tv", "anime"]
State = Literal["planned", "watching", "watched", "paused", "dropped"]
Hash = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
Id = Annotated[str, Field(pattern="^[a-zA-Z0-9_-]{1,80}$")]


def uid() -> str:
    return uuid4().hex


def now() -> str:
    return datetime.now(UTC).isoformat()


def norm(s: str) -> str:
    return " ".join(re.findall("[a-z0-9]+", unidecode(s.lower().replace("ё", "е")).lower()))


def similar(q: str, s: str) -> bool:
    return q in s or (len(q) >= 4 and any(ratio(q, t) >= 78 for t in s.split() + [s]))


class Episode(BaseModel):
    season: int = Field(ge=0)
    number: int = Field(ge=1)
    name: str = ""
    air: date | None = None
    runtime: int = Field(default=0, ge=0)
    score: Score | None = None
    special: bool = False

    @property
    def key(self) -> str:
        return f"{self.season}.{self.number}"


class Event(BaseModel):
    id: Id = Field(default_factory=uid)
    day: date
    episode: str = ""
    inferred: bool = False


class Art(BaseModel):
    hash: Hash
    source: str
    language: str = ""
    width: int
    height: int


class Entry(BaseModel):
    id: Id = Field(default_factory=uid)
    name: str = Field(min_length=1, pattern=r"\S")
    original: str = ""
    description: str = ""
    kind: Kind = "movie"
    year: int = Field(default=0, ge=0, le=9999)
    runtime: int = Field(default=0, ge=0)
    premiere: date | None = None
    ongoing: bool = False
    genres: list[str] = []
    countries: list[str] = []
    cast: list[str] = []
    director: list[str] = []
    collections: list[str] = []
    tags: list[str] = []
    related: list[str] = []
    status: State = "planned"
    score: Score | None = None
    notes: str = ""
    notify: bool = True
    hidden: bool = False
    episodes: list[Episode] = []
    seasons: dict[str, Score] = {}
    events: list[Event] = []
    sources: dict[str, str] = {}
    external: dict[str, str] = {}
    art: list[Art] = []
    poster: Hash | None = None
    added: str = Field(default_factory=now)
    deleted: str | None = None

    @model_validator(mode="after")
    def check(self):
        keys = {e.key for e in self.episodes}
        if len(keys) != len(self.episodes) or any(
            v.episode and v.episode not in keys for v in self.events
        ):
            raise ValueError("episodes")
        if self.poster and not any(a.hash == self.poster for a in self.art):
            raise ValueError("poster")
        if self.deleted:
            datetime.fromisoformat(self.deleted)
        return self


def match(a: Entry, b: Entry) -> int:
    if any(v and b.external.get(k) == v for k, v in a.external.items()):
        return 100
    if a.kind != b.kind or not {norm(a.name), norm(a.original)}.intersection(
        {norm(b.name), norm(b.original)}
    ) - {""}:
        return 0
    return 90 if a.year and a.year == b.year else 55


fields = [
    "name",
    "original",
    "description",
    "year",
    "runtime",
    "premiere",
    "genres",
    "countries",
    "cast",
    "director",
    "related",
    "ongoing",
    "kind",
    "poster",
]


def merge(
    a: Entry, b: Entry, manual: bool = False, priority: dict[str, list[str]] | None = None
) -> Entry:
    x = a.model_copy(deep=True)
    for k in fields:
        src = b.sources.get(k, "manual")
        old = a.sources.get(k, "manual")
        order = (priority or {}).get(k, [])
        val = getattr(b, k)
        if not val and k != "ongoing":
            continue
        if (not getattr(a, k) and k not in a.sources) or (
            not manual
            and old != "manual"
            and (
                src == old
                or src in order
                and (old not in order or order.index(src) < order.index(old))
            )
        ):
            setattr(x, k, val)
            x.sources[k] = src
    x.external = b.external | a.external
    x.art = list({i.hash: i for i in b.art + a.art}.values())
    eps = {e.key: e for e in x.episodes}
    for e in b.episodes:
        if e.key not in eps:
            eps[e.key] = e
        else:
            p = eps[e.key]
            p.air = p.air or e.air
            p.name = p.name or e.name
            p.runtime = p.runtime or e.runtime
            p.score = p.score or e.score
    x.episodes = sorted(eps.values(), key=lambda e: (e.season, e.number))
    if manual:
        for key in ["tags", "collections", "genres", "countries", "cast", "director", "related"]:
            setattr(x, key, list(dict.fromkeys(getattr(a, key) + getattr(b, key))))
        x.notes = "\n".join(dict.fromkeys(filter(None, [a.notes, b.notes])))
        x.score = a.score or b.score
        x.seasons = b.seasons | a.seasons
        x.events = list({e.id: e for e in b.events + a.events}.values())
    return x


def watch(x: Entry, keys: list[str], day: date, repeat: bool = False) -> None:
    seen = {v.episode for v in x.events}
    valid = {e.key for e in x.episodes} | {""}
    for key in dict.fromkeys(keys):
        if key not in valid:
            raise ValueError("episode")
        if repeat or key not in seen:
            x.events.append(Event(day=day, episode=key))
    if x.events and x.status != "watched":
        x.status = "watched" if valid - {""} <= {v.episode for v in x.events} else "watching"
