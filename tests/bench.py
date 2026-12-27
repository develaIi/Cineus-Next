"""Run in a separate process with python -m tests.bench."""

import os
import statistics
import tempfile
import time

home = tempfile.TemporaryDirectory()
os.environ["CINEUS_HOME"] = home.name
from backend.application import Edit, Query, catalog, change
from backend.domain import Entry, Episode
from backend.storage import engine, init, put, tx

init()
with tx() as c:
    for i in range(10000):
        put(
            c,
            Entry(
                id=str(i),
                name="Орбита номер " + str(i),
                kind="tv",
                episodes=[Episode(season=1, number=n + 1) for n in range(20)],
            ),
        )


def measure(fn):
    times = []
    for i in range(50):
        start = time.perf_counter()
        with tx() as c:
            fn(c, i)
        times.append((time.perf_counter() - start) * 1000)
    print(round(statistics.quantiles(times, n=100)[94], 2), flush=True)


measure(lambda c, i: catalog(c, Query(kind="tv")))
measure(lambda c, i: catalog(c, Query(q="orbita nomer " + str(5500 + i))))
measure(lambda c, i: change(c, Edit(action="watch", ids=[str(i)], keys=["1.1"])))
engine.dispose()
home.cleanup()
