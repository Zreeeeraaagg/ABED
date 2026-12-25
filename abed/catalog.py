"""Local, append-only public object store with replaceable resource pointers."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import os
import re
import time
import threading
from bench.fixtures import payload

_catalog_io = threading.RLock()


CHUNK = int(os.environ.get("ABED_CHUNK", "4096"))
if CHUNK not in (4096, 8192):
    raise ValueError("Unsupported chunk geometry")
LIMIT = 8 << 20
DIGEST = re.compile("[0-9a-f]{64}")
PUBLIC = {
    "timetable": ("timetable.pdf", "application/pdf"),
    "notice": ("notice.bin", "application/octet-stream"),
    "sample1m": ("sample1m.bin", "application/octet-stream"),
    "sample8m": ("sample8m.bin", "application/octet-stream"),
}


def during_replace(operation, *args):
    """Windows can deny either side of a simultaneous open and rename."""
    for attempt in range(32):
        try:
            with _catalog_io:
                return operation(*args)
        except PermissionError:
            if os.name != "nt" or attempt == 31:
                raise
            time.sleep(min(0.002 * (2**attempt), 0.05))


def write_atomic(path: Path, body: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        during_replace(os.replace, tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@dataclass(frozen=True)
class Item:
    version: str
    size: int
    chunks: tuple[str, ...]

    def manifest(self, rid):
        return {
            "schema": 1,
            "rid": rid,
            "version": self.version,
            "mime": PUBLIC[rid][1],
            "size": self.size,
            "chunk_size": CHUNK,
            "chunks": list(self.chunks),
        }


class Catalog:
    def __init__(self, store: Path, assets: Path):
        self.store = store
        self.assets = assets.resolve(strict=True)

    def _path(self, rid):
        if rid not in PUBLIC:
            raise KeyError("Resource not public")
        return self.store / "active" / rid

    def _object(self, version):
        if not DIGEST.fullmatch(version):
            raise KeyError("Unknown version")
        return self.store / "objects" / version

    def publish_file(self, rid):
        self._path(rid)
        path = self.assets / PUBLIC[rid][0]
        if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("Publish only regular, allowlisted assets")
        if path.stat().st_size > LIMIT:
            raise ValueError("Object exceeds 8 MiB")
        with path.open("rb") as handle:
            return self.publish(rid, handle.read(LIMIT + 1))

    def publish(self, rid: str, data: bytes) -> Item:
        pointer = self._path(rid)
        if len(data) > LIMIT:
            raise ValueError("Object exceeds 8 MiB")
        if rid == "timetable" and not data.startswith(b"%PDF-"):
            raise ValueError("Expected PDF header")
        version = sha256(data).hexdigest()
        chunks = tuple(
            sha256(data[i : i + CHUNK]).hexdigest() for i in range(0, len(data), CHUNK)
        )
        item = Item(version, len(data), chunks)
        obj = self._object(version)
        # Publish complete immutable content first, then swap just one tiny pointer.
        if (
            not obj.exists()
            or sha256(during_replace(obj.read_bytes)).hexdigest() != version
        ):
            write_atomic(obj, data)
        write_atomic(
            pointer, json.dumps(item.manifest(rid), separators=(",", ":")).encode()
        )
        return item

    def seed(self):
        if not self._path("timetable").exists():
            self.publish_file("timetable")
        if not self._path("notice").exists():
            self.publish("notice", payload(256 << 10))
        if os.getenv("ABED_CONCURRENT") == "1":
            for name, size in (("sample1m", 1 << 20), ("sample8m", 8 << 20)):
                if not self._path(name).exists():
                    self.publish(name, payload(size))

    def manifest(self, rid):
        try:
            return json.loads(during_replace(self._path(rid).read_bytes))
        except FileNotFoundError:
            raise KeyError("Unknown resource") from None

    def active(self):
        for rid in PUBLIC:
            try:
                yield self.manifest(rid)
            except KeyError:
                continue

    def object(self, version: str):
        path = self._object(version)
        if not path.is_file() or path.is_symlink():
            raise KeyError("Unknown version")
        return path
