"""Independent streaming test. Requires about 6 GiB free."""

import os
import tempfile

home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["CINEUS_HOME"] = home.name
import hashlib
import io

from PIL import Image

from backend.domain import Art, Entry
from backend.storage import engine, images, init, put, root, tx
from backend.transfer import backup, digest, read

init()
# A valid WebP with a large, unknown RIFF metadata chunk, skipped by the decoder.
buf = io.BytesIO()
Image.new("RGB", (16, 24)).save(buf, "WEBP")
prefix = buf.getvalue()
size = 8 * 1024**2
arts = []
for i in range(130):
    data = (
        prefix[:4]
        + (len(prefix) + size).to_bytes(4, "little")
        + prefix[8:]
        + b"JUNK"
        + size.to_bytes(4, "little")
        + i.to_bytes(4, "little")
        + bytes(size - 4)
    )
    h = hashlib.sha256(data).hexdigest()
    (images / h).write_bytes(data)
    arts.append(Art(hash=h, source="test", width=16, height=24))
with tx() as c:
    put(c, Entry(name="Large", art=arts))
archive = backup(root / "large.zip")
assert archive.stat().st_size > 1024**3
for a in arts:
    (images / a.hash).unlink()
rows = read(archive, {})[0]
assert rows[0].art == arts
for a in arts:
    assert digest(images / a.hash) == a.hash
print("OK", archive.stat().st_size)
engine.dispose()
home.cleanup()
