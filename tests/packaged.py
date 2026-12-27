"""Smoke-test the real one-file server and verify pipe-driven shutdown."""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

with tempfile.TemporaryDirectory() as d:
    started = time.perf_counter()
    child = subprocess.Popen(
        [sys.argv[1], "--sidecar"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=dict(os.environ, CINEUS_HOME=d),
    )
    try:
        url, token = child.stdout.readline().decode().strip().split("#")
        assert url.startswith("http://127.0.0.1:")
        print("ready, seconds:", time.perf_counter() - started)
        http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        assert b"Cineus" in http.open(url).read()
        req = urllib.request.Request(url + "api/v1/settings", headers={"X-Session": token})
        assert json.load(http.open(req))["lang"] == "ru"
    finally:
        child.stdin.close()
        assert child.wait(15) == 0
