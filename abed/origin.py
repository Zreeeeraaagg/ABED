"""Serve a single byte range or a complete pinned identity representation."""

import re
from fastapi import HTTPException, Response
from .catalog import CHUNK


def interval(header, size):
    """Return half-open span. Ignore unknown units and unsupported multi-range requests."""
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", header.strip(), re.I)
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()

    # Clamp arbitrarily long decimal offsets without converting an unbounded integer.
    def value(raw):
        return int((raw.lstrip("0") or "0")[:10])

    if first:
        start = value(first)
        if last and value(last) < start:
            return None
        return start, min(size, value(last) + 1) if last else size
    return max(0, size - value(last)), size


def serve(cat, ledger, request, version, index=None):
    try:
        file = cat.object(version)
    except KeyError:
        raise HTTPException(404, "Unknown version") from None
    size = file.stat().st_size
    headers = {
        "Cache-Control": "no-store, no-transform",
        "X-Content-Type-Options": "nosniff",
    }
    status, start, end = 200, 0, size
    if index is not None:
        if index < 0 or index * CHUNK >= size:
            raise HTTPException(404, "Unknown chunk")
        start = index * CHUNK
        end = min(size, start + CHUNK)
    else:
        etag = '"' + version + '"'
        headers.update(
            {
                "ETag": etag,
                "Accept-Ranges": "bytes",
                "Content-Disposition": "attachment",
            }
        )
        if request.headers.get("if-range", etag) == etag:
            span = interval(request.headers.get("range", ""), size)
            if span:
                start, end = span
                if start >= end:
                    headers["Content-Range"] = f"bytes */{size}"
                    ledger.asset(request, version, 416, start, 0)
                    return Response(status_code=416, headers=headers)
                headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
                status = 206
    with file.open("rb") as f:
        f.seek(start)
        body = f.read(end - start)
    if len(body) != end - start:
        raise HTTPException(503, "Incomplete object")
    ledger.asset(request, version, status, start, len(body))
    return Response(
        body, status_code=status, headers=headers, media_type="application/octet-stream"
    )
