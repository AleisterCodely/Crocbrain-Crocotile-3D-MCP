import stat
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from types import SimpleNamespace

import anyio
import pytest

from crocotile_mcp import server
from crocotile_mcp.workspace import Problem, Workspace, regular


def test_link_metadata():
    # Exercise both rejection branches even on hosts that cannot create symlinks.
    fake = SimpleNamespace(st_mode=stat.S_IFLNK, st_nlink=1)
    assert not regular(fake)
    fake.st_mode = stat.S_IFREG
    fake.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert not regular(fake)
    fake.st_file_attributes = 0
    assert regular(fake)


def test_frame_limit(monkeypatch):
    monkeypatch.setattr(
        server.sys, "stdin", SimpleNamespace(buffer=BytesIO(b"x" * (server.MAX_LINE + 2)))
    )

    async def consume():
        async for _ in server.BoundedStdin():
            pytest.fail("Oversized input reached the SDK")

    anyio.run(consume)


def test_racing_writers(tmp_path):
    def save(data):
        try:
            Workspace(tmp_path).publish("new.png", data, ".png")
        except Problem:
            return None
        return data

    items = [bytes([i]) * 32768 for i in range(12)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        successes = [v for v in pool.map(save, items) if v is not None]
    assert successes == [(tmp_path / "new.png").read_bytes()]
    assert len(list(tmp_path.iterdir())) == 1


def test_read_only_storage(tmp_path):
    with pytest.raises(Problem, match="read-only"):
        Workspace(tmp_path, True).publish("new.png", b"test", ".png")
    assert not list(tmp_path.iterdir())
