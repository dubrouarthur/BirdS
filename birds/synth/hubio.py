"""Streaming reads of Hugging Face Hub dataset files, with nothing but httpx (+ pyarrow for parquet).

Nothing is downloaded whole: JSONL (plain or gzip) is read line by line from one HTTP stream, a JSON
array is decoded item by item, and parquet is read row group by row group through HTTP range requests
(`RangeFile`), projecting only the columns a converter needs. Memory stays at one row group / one line.

The session proxy injects the Hub token; outside a session, `HF_TOKEN` is sent when it is set.
"""

from __future__ import annotations

import io
import json
import os
import zlib
from collections.abc import Iterator

HUB = "https://huggingface.co"
CHUNK = 1 << 20


def _client():
    import httpx

    headers = {"User-Agent": "bird-data-builder/1.0"}
    token = os.environ.get("HF_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.Client(follow_redirects=True, timeout=httpx.Timeout(120.0, connect=30.0), headers=headers)


def url(repo: str, path: str, revision: str = "main") -> str:
    return f"{HUB}/datasets/{repo}/resolve/{revision}/{path}"


def list_files(repo: str, prefix: str = "") -> list[tuple[str, int]]:
    """(path, size) of every file of a dataset repo (paginated tree API), optionally under `prefix`."""
    out: list[tuple[str, int]] = []
    with _client() as c:
        nxt = f"{HUB}/api/datasets/{repo}/tree/main/{prefix}".rstrip("/")
        params: dict | None = {"recursive": "true"}
        while nxt:
            r = c.get(nxt, params=params)
            r.raise_for_status()
            out += [(x["path"], int(x.get("size") or 0)) for x in r.json() if x.get("type") == "file"]
            nxt, params = r.links.get("next", {}).get("url"), None
    return out


# ------------------------------------------------------------------------------------------- jsonl
def iter_lines(repo: str, path: str, max_bytes: int = 0) -> Iterator[str]:
    """Lines of a (possibly .gz) text file, streamed. max_bytes > 0 stops after that many raw bytes."""
    gz = path.endswith(".gz")
    with _client() as c, c.stream("GET", url(repo, path)) as r:
        r.raise_for_status()
        dec = zlib.decompressobj(16 + zlib.MAX_WBITS) if gz else None
        buf, seen = b"", 0
        for chunk in r.iter_bytes(CHUNK):
            seen += len(chunk)
            buf += dec.decompress(chunk) if dec else chunk
            *lines, buf = buf.split(b"\n")
            for line in lines:
                if line.strip():
                    yield line.decode("utf-8", "replace")
            if max_bytes and seen >= max_bytes:
                return  # the partial last line is dropped
        if dec:
            buf += dec.flush()
        if buf.strip():
            yield buf.decode("utf-8", "replace")


def iter_jsonl(repo: str, path: str, max_bytes: int = 0) -> Iterator[dict]:
    for line in iter_lines(repo, path, max_bytes):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield obj


def iter_json_array(repo: str, path: str, max_bytes: int = 0) -> Iterator[dict]:
    """Items of a top-level JSON array (`[{...}, {...}]`), decoded incrementally from the stream."""
    dec = json.JSONDecoder()
    with _client() as c, c.stream("GET", url(repo, path)) as r:
        r.raise_for_status()
        buf, pos, started, seen = "", 0, False, 0
        tail = b""
        for chunk in r.iter_bytes(CHUNK):
            seen += len(chunk)
            data = tail + chunk
            try:
                text = data.decode("utf-8")
                tail = b""
            except UnicodeDecodeError as e:  # a multi-byte character cut by the chunk boundary
                text, tail = data[: e.start].decode("utf-8"), data[e.start :]
            buf = buf[pos:] + text
            pos = 0
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n,":
                    pos += 1
                if not started:
                    if pos < len(buf) and buf[pos] == "[":
                        started, pos = True, pos + 1
                        continue
                    break
                if pos >= len(buf) or buf[pos] == "]":
                    break
                try:
                    obj, end = dec.raw_decode(buf, pos)
                except ValueError:
                    break  # incomplete item: wait for more bytes
                pos = end
                if isinstance(obj, dict):
                    yield obj
            if max_bytes and seen >= max_bytes:
                return


# ------------------------------------------------------------------------------------------- parquet
class RangeFile(io.RawIOBase):
    """Seekable read-only file over HTTP range requests, with a small read-ahead cache."""

    def __init__(self, repo: str, path: str, block: int = 8 << 20):
        super().__init__()
        self._c = _client()
        r = self._c.head(url(repo, path))
        r.raise_for_status()
        self._url = str(r.url)
        self.size = int(r.headers.get("content-length") or 0)
        if not self.size:
            raise OSError(f"no size for {repo}/{path}")
        self._pos, self._block = 0, block
        self._cache: tuple[int, bytes] = (0, b"")

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = 0) -> int:
        base = {0: 0, 1: self._pos, 2: self.size}[whence]
        self._pos = max(0, base + offset)
        return self._pos

    def _fetch(self, start: int, end: int) -> bytes:
        for attempt in range(4):
            try:
                r = self._c.get(self._url, headers={"Range": f"bytes={start}-{end - 1}"})
                r.raise_for_status()
                return r.content
            except Exception:
                if attempt == 3:
                    raise
        return b""

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self.size - self._pos
        n = min(n, self.size - self._pos)
        if n <= 0:
            return b""
        start, data = self._cache
        if not (start <= self._pos and self._pos + n <= start + len(data)):
            if n >= self._block:
                out = self._fetch(self._pos, self._pos + n)
                self._pos += len(out)
                return out
            start = self._pos
            data = self._fetch(start, min(self.size, start + self._block))
            self._cache = (start, data)
        out = data[self._pos - start : self._pos - start + n]
        self._pos += len(out)
        return out

    def readinto(self, b) -> int:
        out = self.read(len(b))
        b[: len(out)] = out
        return len(out)

    def close(self) -> None:
        self._c.close()
        super().close()


def iter_parquet(repo: str, path: str, columns: list[str] | None = None, batch: int = 256) -> Iterator[dict]:
    """Rows of a remote parquet file, one row group at a time, only `columns` (None = all)."""
    import pyarrow.parquet as pq

    with RangeFile(repo, path) as f:
        pf = pq.ParquetFile(f)
        names = set(pf.schema_arrow.names)
        cols = [c for c in columns if c.split(".")[0] in names] if columns else None  # "a.b" = a struct child
        for g in range(pf.num_row_groups):
            for b in pf.iter_batches(batch_size=batch, row_groups=[g], columns=cols):
                yield from b.to_pylist()


def iter_rows(repo: str, path: str, columns: list[str] | None = None, max_bytes: int = 0) -> Iterator[dict]:
    """Dispatch on the file extension."""
    if path.endswith(".parquet"):
        yield from iter_parquet(repo, path, columns)
    elif path.endswith((".jsonl", ".jsonl.gz", ".json.gz")):
        yield from iter_jsonl(repo, path, max_bytes)
    elif path.endswith(".json"):
        yield from iter_json_array(repo, path, max_bytes)
    else:
        raise ValueError(f"unsupported file type: {path}")
