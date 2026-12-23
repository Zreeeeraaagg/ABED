"""Separate origin issuance from client-verified delivery."""

import json
import os
from pathlib import Path
import re
from threading import Lock
from time import time_ns
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from typing import Annotated

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,96}$")]
ByteCount = Annotated[int, Field(ge=0, le=1 << 30)]


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: Identifier
    rid: Literal["notice", "timetable", "sample1m", "sample8m"]
    version: str = Field(pattern="^[0-9a-f]{64}$")
    consent: bool
    cache_state: Literal["memory", "unknown"]


class Result(BaseModel):
    shared: bool = False
    model_config = ConfigDict(extra="forbid", strict=True)
    run_id: Identifier
    request_id: Identifier
    transfer_id: Identifier
    rid: Literal["notice", "timetable", "sample1m", "sample8m"]
    version: str = Field(pattern="^([0-9a-f]{64}|unknown)$")
    policy: Literal["auto", "whole", "chunks"]
    source: Literal["Origin", "Peer", "Peer + Origin", "Local cache", "None"]
    outcome: Literal["ok", "failed", "canceled", "timeout"]
    scheduled_ms: float = Field(ge=0, allow_inf_nan=False)
    elapsed_ms: float = Field(ge=0, allow_inf_nan=False)
    origin: ByteCount
    peer: ByteCount
    cache: ByteCount
    discarded: ByteCount


class Ledger:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / f"events-{os.getpid()}.jsonl"
        self.lock = Lock()
        self.bytes = self.gets = self.errors = 0

    def record(self, kind, **values):
        with self.lock:
            if kind == "asset":
                self.bytes += values["issued"]
                self.gets += 1
            try:
                with self.path.open("a", encoding="utf-8") as out:
                    out.write(
                        json.dumps(dict(kind=kind, at_ns=time_ns(), **values)) + "\n"
                    )
            except OSError:
                self.errors += 1

    def asset(self, request, version, status, start, issued):
        fields = {}
        for name in ("run_id", "transfer_id", "request_id"):
            value = request.headers.get("x-abed-" + name.replace("_", "-"), "")
            fields[name] = (
                value if re.fullmatch("[a-zA-Z0-9_-]{1,96}", value) else "anonymous"
            )
        self.record(
            "asset",
            version=version,
            status=status,
            start=start,
            issued=issued,
            **fields,
        )

    def snapshot(self):
        with self.lock:
            return {
                "origin_bytes": self.bytes,
                "origin_requests": self.gets,
                "log_errors": self.errors,
            }
