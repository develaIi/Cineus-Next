import json
import socket
import sys
import threading
import time
import webbrowser

import uvicorn
from filelock import FileLock

from backend import api
from backend.storage import root


def main():
    with FileLock(str(root / "instance.lock"), timeout=0), socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        api.host = "127.0.0.1:" + str(sock.getsockname()[1])
        url = "http://" + api.host + "/#" + api.secret
        server = uvicorn.Server(
            uvicorn.Config(
                api.app, access_log=False, log_level="critical", timeout_graceful_shutdown=4
            )
        )

        def ready():
            while not server.started:
                time.sleep(0.03)
            if "--sidecar" in sys.argv:
                print(url, flush=True)
                sys.stdin.buffer.read(1)
                server.should_exit = True
            else:
                webbrowser.open(url)

        threading.Thread(target=ready, daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    if "--schema" in sys.argv:
        with open("openapi.json", "w", encoding="utf8") as f:
            json.dump(api.app.openapi(), f)
    else:
        main()
