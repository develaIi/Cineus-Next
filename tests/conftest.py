import os
import tempfile

import pytest

home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["CINEUS_HOME"] = home.name
from backend import storage

storage.init()


@pytest.fixture
def connection():
    with storage.tx() as c:
        c.execute("delete from title")
        c.execute("delete from change_log")
        c.execute("delete from search_index")
        yield c
