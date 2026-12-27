import os
import subprocess
import sys
from pathlib import Path

if not Path("dist/index.html").is_file():
    raise SystemExit("npm run build first")
args = [
    "--clean",
    "--noconfirm",
    "--onefile",
    "--name",
    "cineus-api",
    "--distpath",
    "out",
    "--add-data",
    "dist:dist",
    "--add-data",
    "backend/migrations:backend/migrations",
    "--collect-all",
    "keyring",
    "--collect-data",
    "text_unidecode",
    "--hidden-import",
    "sqlalchemy.dialects.sqlite",
    "--hidden-import",
    "alembic.autogenerate",
    "--hidden-import",
    "uvicorn.protocols.http.h11_impl",
    "--hidden-import",
    "socksio",
]
if os.name == "nt":
    args.extend(["--collect-all", "win32ctypes", "--collect-all", "winotify"])
subprocess.run([sys.executable, "-m", "PyInstaller", *args, "run.py"], check=True)
