from collections import Counter
from datetime import date
from typing import Literal

from pydantic import BaseModel

from .domain import Entry, State, match, merge, norm, now, watch
from .storage import commit, get, links, undo


class Query(BaseModel):
    q: str = ""
    kind: str = ""
    status: str = ""
    year: int = 0
    score: float = 0
    runtime: int = 0
    attr: dict[str, str] = {}
    trash: bool = False
    sort: Literal["added", "year", "name", "score", "runtime"] = "added"
    cursor: int = 0
    suggest: bool = False


class Card(BaseModel):
    id: str
    name: str
    kind: str
    year: int
    runtime: int
    status: str
    poster: str | None
    score: float | None
    average: float | None
    done: int
    total: int
    next: str
    reason: str
    hidden: bool


def catalog(c, f):
    where = ["t.deleted is " + ("not null" if f.trash else "null")]
    args = []
    for k in ("kind", "status", "year"):
        if v := getattr(f, k):
            where.append(k + "=?")
            args.append(v)
    if f.runtime:
        where.append("runtime between 1 and ?")
        args.append(f.runtime)
    if f.score:
        where.append("coalesce(score,(select round(avg(score)*2)/2 from episode where id=t.id))=?")
        args.append(f.score)
    for k, v in f.attr.items():
        if k in links and v:
            where.append(
                f"exists(select 1 from link_{links[k]} l where l.id=t.id and role=? and instr(fold(name),fold(?))>0)"
            )
            args.extend([k, v])
    if q := norm(f.q):
        expr = " ".join(w + "*" for w in q.split())
        if c.execute("select 1 from search_index where words match ? limit 1", (expr,)).fetchone():
            where.append("t.rowid in (select rowid from search_index where words match ?)")
            args.append(expr)
        else:
            where.append("similar(?,t.search)")
            args.append(q)
    order = {
        "year": "year desc",
        "added": "added desc",
        "name": "name collate nocase",
        "score": "coalesce(score,average) desc",
        "runtime": "runtime desc",
    }[f.sort]
    reason = "''"
    if f.suggest:
        where.append(
            "hidden=0 and status in ('planned','paused','watching') and not exists(select 1 from link_genre a where a.id=t.id and fold(a.name) in ('adult','эротика','хентай','hentai','pornography','18+'))"
        )
        reason = """coalesce((select group_concat(g.name,', ') from link_genre g where g.id=t.id and g.name in (select link_genre.name from link_genre join user_state using(id) join title using(id) where score>=8 and deleted is null)),'')"""
        order = "length(reason) desc," + order
    sorting = order.replace("average", "(select avg(score) from episode where id=t.id)").replace(
        "length(reason)", f"length({reason})"
    )
    sql = f"""with page as materialized (select t.id,t.name,kind,year,runtime,status,poster,score,hidden,added,{reason} reason
 from title t join user_state using(id) where {" and ".join(where)} order by {sorting},t.id limit 60 offset ?)
 select t.id,t.name,kind,year,runtime,status,poster,score,
 (select avg(score) from episode where id=t.id) average,
 (select count(distinct k) from viewing where id=t.id),
 (select count(*) from episode where id=t.id),
 coalesce((select k from episode e where e.id=t.id and not exists(select 1 from viewing v where v.id=e.id and v.k=e.k) order by season,cast(substr(k,instr(k,'.')+1) as integer) limit 1),''),
 reason,hidden from page t order by {order},t.id"""
    return [Card(**dict(zip(Card.model_fields, row))) for row in c.execute(sql, [*args, f.cursor])]


class Edit(BaseModel):
    action: Literal[
        "save", "delete", "restore", "merge", "watch", "state", "undo", "hide", "refresh", "tag"
    ]
    entries: list[Entry] = []
    ids: list[str] = []
    day: date | None = None
    keys: list[str] = []
    status: State = "planned"
    force: bool = False
    text: str = ""


def change(c, e):
    if e.action == "undo":
        undo(c)
        return
    items = [get(c, i) for i in e.ids]
    if e.action == "save":
        items = e.entries
        for x in items:
            if not e.force and not c.execute("select 1 from title where id=?", (x.id,)).fetchone():
                for (raw,) in c.execute(
                    "select payload from title where deleted is null and kind=?", (x.kind,)
                ):
                    if match(x, Entry.model_validate_json(raw)):
                        raise ValueError("duplicate")
    elif e.action == "merge":
        a, b = items
        if a.id == b.id:
            raise ValueError("duplicate")
        commit(c, [merge(a, b, True)], [b.id])
        return
    elif e.action == "refresh":
        items = [
            merge(get(c, x.id), x, priority={k: [v] for k, v in x.sources.items()})
            for x in e.entries
        ]
    else:
        for x in items:
            if e.action == "delete":
                x.deleted = now()
            if e.action == "restore":
                x.deleted = None
            if e.action == "tag" and e.text and e.text not in x.tags:
                x.tags.append(e.text)
            if e.action == "hide":
                x.hidden = not x.hidden
            if e.action == "watch":
                watch(x, e.keys, e.day or date.today(), e.force)
            if e.action == "state":
                x.status = e.status
                if e.status == "watched":
                    watch(x, [a.key for a in x.episodes] or [""], e.day or date.today())
    commit(c, items)


class Release(BaseModel):
    id: str
    day: str
    label: str
    key: str
    notify: bool


def calendar(c):
    return [
        Release(id=i, day=d, label=name, key=k, notify=n)
        for i, d, name, k, n in c.execute("""select t.id,premiere,t.name,'',notify from title t join user_state using(id) where deleted is null and premiere!=''
 union all select t.id,air,t.name,e.k,notify from episode e join title t using(id) join user_state using(id) where deleted is null and air!='' order by 2""")
    ]


def stats(c, start, end):
    counts = {k: Counter() for k in ["genres", "cast", "director", "score", "days", "summary"]}
    for i, n, d, missing in c.execute(
        """select v.id,coalesce(nullif(e.runtime,0),t.runtime),v.day,v.inferred from viewing v join title t using(id) left join episode e on v.id=e.id and e.k=v.k where deleted is null and day between ? and ?""",
        (start, end),
    ):
        s = counts["summary"]
        s["views"] += 1
        s["minutes"] += n
        s["unknown"] += int(not n)
        s["inferred"] += missing
        counts["days"][d[:7]] += 1
        for role in ["genres", "cast", "director"]:
            counts[role].update(
                r[0]
                for r in c.execute(
                    f"select name from link_{links[role]} where id=? and role=?", (i, role)
                )
            )
    for score, n in c.execute(
        """select coalesce(e.score,u.score),count(*) from viewing v join user_state u using(id) join title t using(id) left join episode e on e.id=v.id and e.k=v.k where deleted is null and day between ? and ? group by 1""",
        (start, end),
    ):
        if score:
            counts["score"][str(score)] = n
    return {k: dict(v.most_common(30)) for k, v in counts.items()}
