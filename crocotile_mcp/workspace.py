"""Flat, local, immutable project store. The host chooses the directory at startup."""

import hashlib
import json
import os
import re
import stat
import tempfile
import threading
from contextlib import suppress
from pathlib import Path

MAX_BYTES = 16 * 1024**2
DEFAULT_WRITE_MIB = 256
EXTENSIONS = {".crocotile", ".c3dp", ".png", ".glb", ".gif"}
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{x}{i}" for x in ("COM", "LPT") for i in range(10))}


class Problem(ValueError):
    """Safe, actionable message for an agent."""


def require(condition, message):
    if not condition:
        raise Problem(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def decode(data):
    def clean(items):
        result = {}
        for key, value in items:
            require(
                key not in ("__proto__", "constructor", "prototype") and key not in result,
                "Unsafe or duplicate JSON key",
            )
            result[key] = value
        return result

    try:
        # Bound dense arrays and objects before materializing them in memory.
        raw = data.decode("utf-8-sig") if isinstance(data, bytes) else data
        require(sum(raw.count(c) for c in "[{,") <= 1_500_000, "JSON too complex")
        doc = json.loads(raw, object_pairs_hook=clean)
        require(isinstance(doc, dict), "Expected a JSON object")
        # Reject non-finite values and unpaired surrogates before SDK serialization.
        json.dumps(doc, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return doc
    except Problem:
        raise
    except (ValueError, RecursionError):
        raise Problem("Invalid or unsafe JSON document") from None


def filename(name, extensions=EXTENSIONS):
    require(
        re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{0,94}[a-zA-Z0-9_-]?\.[a-z0-9]+", name)
        and name.split(".")[0].rstrip().upper() not in RESERVED
        and not name.split(".")[0].endswith(" ")
        and Path(name).suffix in extensions,
        "Use a simple workspace filename and the correct extension. No paths or extra dots.",
    )
    return name


def regular(info):
    return (
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


class Workspace:
    def __init__(self, root, read_only=False, max_write_mib=DEFAULT_WRITE_MIB):
        self.root = Path(root).resolve(strict=True)
        require(self.root.is_dir(), "Choose an existing directory")
        self._identity = self.root.lstat()
        self._lock = threading.Lock()
        require(max_write_mib > 0, "Use a positive write budget in MiB")
        self.remaining = 0 if read_only else max_write_mib * 1024**2
        self.read_only = read_only

    def _check_root(self):
        try:
            current = self.root.lstat()
        except OSError:
            raise Problem("Workspace unavailable. Restart the server.") from None
        require(
            stat.S_ISDIR(current.st_mode) and os.path.samestat(self._identity, current),
            "Workspace changed. Restart the server.",
        )

    def files(self):
        self._check_root()
        result = []
        with os.scandir(self.root) as entries:
            for entry in entries:
                try:
                    filename(entry.name)
                    # Windows DirEntry.stat caches a zero link count. Query the file itself.
                    info = os.lstat(entry.path)
                    if regular(info):
                        result.append(dict(name=entry.name, bytes=info.st_size))
                except (OSError, Problem):
                    continue
                require(len(result) <= 2000, "Workspace too large. Choose a smaller directory.")
        return sorted(result, key=lambda f: f["name"])

    def read(self, name, suffix):
        self._check_root()
        path = self.root / filename(name, {suffix})
        try:
            before = path.lstat()
            require(
                regular(before) and before.st_size <= MAX_BYTES,
                "Input must be a regular, unlinked file up to 16 MiB",
            )
            flags = (
                os.O_RDONLY
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
            )
            with os.fdopen(os.open(path, flags), "rb") as stream:
                info = os.fstat(stream.fileno())
                require(
                    regular(info) and os.path.samestat(before, info), "Input changed while opening"
                )
                data = stream.read(MAX_BYTES + 1)
                after = os.fstat(stream.fileno())
                require(
                    len(data) == info.st_size == after.st_size
                    and info.st_mtime_ns == after.st_mtime_ns
                    and os.path.samestat(after, path.lstat())
                    and regular(after),
                    "Input changed while reading. Retry with a stable snapshot.",
                )
                return data
        except OSError:
            raise Problem("Cannot open workspace input. Check workspace_list.") from None

    def check_output(self, name, suffix, size=0):
        require(not self.read_only, "Workspace is read-only")
        self._check_root()
        path = self.root / filename(name, {suffix})
        require(size <= MAX_BYTES, "Output exceeds 16 MiB. Split the project.")
        require(size <= self.remaining, "Server write budget exhausted. Review workspace usage.")
        require(not os.path.lexists(path), "Output exists. Pick a fresh, versioned filename.")
        return path

    def publish(self, name, data, suffix):
        with self._lock:
            path = self.check_output(name, suffix, len(data))
            self._publish(path, data)
            self.remaining -= len(data)
        return dict(file=name, sha256=digest(data), bytes=len(data))

    def _publish(self, path, data):
        temp = None
        identity = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as f:
                temp = Path(f.name)
                identity = os.fstat(f.fileno())
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            # Link publishes the complete file without replacing an existing entry.
            self._check_root()
            require(os.path.samestat(identity, temp.lstat()), "Temporary file changed")
            os.link(temp, path, follow_symlinks=False)
        except FileExistsError:
            raise Problem("Output exists. Pick a fresh, versioned filename.") from None
        except OSError:
            raise Problem(
                "Cannot publish. Check permissions, free space and hard-link support."
            ) from None
        finally:
            if temp is not None and identity is not None:
                with suppress(OSError, Problem):
                    self._check_root()
                    if os.path.samestat(identity, temp.lstat()):
                        temp.unlink()
