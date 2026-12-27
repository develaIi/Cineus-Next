import asyncio
import json
import logging
import re
import shutil
import sys
import threading
import time
from datetime import date
from pathlib import Path

from .application import calendar
from .domain import merge, uid
from .network import Provider, hosts
from .storage import commit, get, images, prefs, root, tx
from .transfer import backup, conflicts, read

running: dict[str, dict] = {}


def launch(path, mapping, replace):
    i = uid()
    with tx() as c:
        c.execute("insert into job values(?,'running',0,'')", (i,))
    state = running[i] = dict(progress=0, cancel=False, state="running", message="")

    def tick(n, total):
        state["progress"] = int(n * 99 / total)
        if state["cancel"]:
            raise InterruptedError()

    def run():
        try:
            items, _, warnings, settings = read(path, mapping)
            if not items or any(s.endswith(" · invalid") for s in warnings):
                raise ValueError()
            with tx() as c:
                good, bad = conflicts(c, items, replace)
                if replace and bad:
                    raise ValueError()
                if settings:
                    from .api import Options

                    settings = Options.model_validate(settings).model_dump(
                        include={"smart", "priority"}
                    )
                commit(
                    c,
                    good,
                    [r[0] for r in c.execute("select id from title")] if replace else [],
                    tick,
                    settings if replace else None,
                )
                tick(1, 1)
            state.update(progress=100, state="done", message=str(len(good)))
        except InterruptedError:
            state.update(state="cancelled")
        except Exception:
            state.update(state="failed")
        finally:
            with tx() as c:
                c.execute(
                    "update job set state=?,progress=?,message=? where id=?",
                    (state["state"], state["progress"], state["message"], i),
                )

    threading.Thread(target=run, daemon=True).start()
    return i


def maintenance():
    today = date.today()
    with tx() as c:
        opts = prefs(c)
        rows = calendar(c)
        hashes = {r[0] for r in c.execute("select hash from image")}
        for (raw,) in c.execute("select before from change_log"):
            for old in json.loads(raw).values():
                if isinstance(old, str):
                    hashes.update(a["hash"] for a in json.loads(old)["art"])
        for r in rows:
            if (
                r.notify
                and r.day == str(today)
                and c.execute(
                    "insert or ignore into notification values(?,?,?,?)",
                    (r.id, r.key, r.day, r.label),
                ).rowcount
                and sys.platform == "win32"
            ):
                try:
                    from winotify import Notification

                    Notification(
                        app_id="Cineus Next",
                        title=re.sub(r"[^\w .-]", "", r.label)[:100],
                        msg=r.day + " " + r.key,
                    ).show()
                except Exception:
                    pass
        if not c.execute("select count(*) from title").fetchone()[0]:
            return
    for file in images.iterdir():
        if file.name.split(".")[0] not in hashes and file.stat().st_mtime < time.time() - 7 * 86400:
            file.unlink(missing_ok=True)
    folder = root / "backups"
    daily = folder / f"daily-{today}.zip"
    if not daily.exists():
        backup(daily)
    weekly = folder / today.strftime("weekly-%G-%V.zip")
    if not weekly.exists():
        shutil.copyfile(daily, weekly)
    for prefix, count in [("daily", 7), ("weekly", 4)]:
        for f in sorted(folder.glob(prefix + "-*.zip"), reverse=True)[count:]:
            f.unlink()
    if opts.get("folder"):
        target = Path(opts["folder"]) / daily.name
        if not target.exists():
            partial = target.with_suffix(".partial")
            shutil.copyfile(daily, partial)
            partial.replace(target)


async def refresh(x, opts):
    errors = []
    successful = False
    for p, i in x.external.items():
        if p in opts.get("enabled", []) and p in hosts:
            try:
                y, _ = await Provider(p, opts).details(i)
                successful = True
            except Exception as exc:
                errors.append(exc)
                continue
            x = merge(x, y, priority=opts.get("priority", {}).get(opts.get("lang", "ru"), {}))
    if errors and not successful:
        raise errors[0]
    return x


async def schedule():
    await asyncio.sleep(10)
    while True:
        try:
            await asyncio.to_thread(maintenance)
            with tx() as c:
                opts = prefs(c)
                ids = [
                    r[0]
                    for r in c.execute(
                        "select distinct id from title join external_id using(id) where deleted is null and (ongoing or ?=1)",
                        (date.today().day,),
                    )
                ]
            if opts.get("auto"):
                for i in ids:
                    try:
                        with tx() as c:
                            x = get(c, i)
                        y = await refresh(x, opts)
                        with tx() as c:
                            if y != x and get(c, i) == x:
                                commit(c, [y])
                    except Exception:
                        continue
        except Exception:
            logging.getLogger("cineus").warning('{"code":"maintenance"}')
        await asyncio.sleep(86400)
