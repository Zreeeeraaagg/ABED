"""Aggregate only completed receiver transfers. Count issued origin bytes even on failure."""

from dataclasses import dataclass, field
from statistics import mean
from math import ceil


@dataclass
class Sample:
    count: int = 0
    gets: int = 0
    issued: int = 0
    queued_ms: float = 0
    peak: int = 0
    failures: int = 0
    peer: int = 0
    origin: int = 0
    cache: int = 0
    seed_bytes: int = 0
    seed_gets: int = 0
    times: list = field(default_factory=list)
    responses: list = field(default_factory=list)
    peer_times: list = field(default_factory=list)
    senders: set = field(default_factory=set)
    allocation: dict = field(default_factory=dict)
    worker_gets: list = field(default_factory=lambda: [0, 0])

    def charge(self, size, queued, seed, worker=0):
        if seed:
            self.seed_bytes += size
            self.seed_gets += 1
        else:
            self.worker_gets[worker] += 1
            self.issued += size
            self.gets += 1
            self.queued_ms += queued * 1000

    def complete(self, result, sources):
        self.count += 1
        self.times.append(result["duration"])
        self.responses.append(result["response"])
        self.peer += result["peer"]
        self.origin += result["origin"]
        self.cache += result["cache"]
        if result["peer"]:
            self.peer_times.append(result["duration"])
            for name, size in sources.items():
                if size:
                    self.senders.add(name)
                    self.allocation[name] = self.allocation.get(name, 0) + size

    def summary(self):
        def avg(xs):
            return round(mean(xs), 2) if xs else None

        return dict(
            verified=self.count,
            failed=self.failures,
            gets=self.gets,
            issued=self.issued,
            peer=self.peer,
            origin=self.origin,
            cache=self.cache,
            peak=self.peak,
            seedBytes=self.seed_bytes,
            seedGets=self.seed_gets,
            contributors=len(self.senders),
            allocation=dict(self.allocation),
            workers=self.worker_gets.copy(),
            response=avg(self.responses),
            delivery=avg(self.times),
            peerTime=avg(self.peer_times),
            p95=round(sorted(self.times)[ceil(0.95 * self.count) - 1], 2)
            if self.count
            else None,
            queue=round(self.queued_ms / self.gets, 2) if self.gets else 0,
        )
