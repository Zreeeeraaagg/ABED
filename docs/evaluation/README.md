# ABED · Evaluation results

[Demo walkthrough](../../HANDOFF.md) · [Scorecard](scorecard.json) · [Independent calculations](crosscheck.json) · [Diagnostics](diagnostics.json)

The reference run used the [Day 6 build](https://github.com/Zreeeeraaagg/ABED/commit/2182facf2c4e9e4bac9acf02a01757a60d6ce675) on one Windows computer. The lab used two workers behind HTTPS, four receiver contexts, two warm senders, a 256 KiB notice and a serialized 1 MiB/s origin. Thirty paired blocks scheduled 9,300 loads. The burst subset contains 3,600 loads per arm.

| Measure | Whole HTTP | Assisted |
|---|---:|---:|
| Verified by deadline | 4,649 / 4,650 | 4,650 / 4,650 |
| Verified burst loads | 3,600 / 3,600 | 3,600 / 3,600 |
| Burst payload before seed charge | 900 MiB | 22.5 MiB |
| Burst origin GETs before seed charge | 3,600 | 90 |
| Overall scheduled-to-frame p95 among successes | 993.4 ms | 326.5 ms |
| Overall invocation-to-frame p95 among successes | 981.4 ms | 309.5 ms |
| Overall decision p95 among observed controls | 8.1 ms | 6.9 ms |

Charging both warm-up fetches in every assisted arm reduces the burst savings from **97.50% to 95.83%**. The hot median paired p95 ratio was 0.381 with a one-sided 95% upper bound of 0.416, below 1.10. These are paired estimates, distinct from pooled percentiles. See [scorecard](scorecard.json) and [cross-check](crosscheck.json).

## Limits and exceptions

One [HTTP request](whole-replays.json) missed its 15-second deadline outside the burst. A separate [reversal challenge](reversal-replays.json) missed 17 deadlines after a 13.35-second gap between events. The cause remains undetermined. Three diagnostic replays of each affected arm passed all 930 calls. Original misses remain in their respective results. The extra reversal trial is inconclusive.

The single unthrottled comparison favored HTTP at 74.4 ms p95 versus 257.9 ms with assistance. With no warm senders the system saved no origin payload. Physical campus Wi-Fi, Safari hardware and container startup remain untested.

## Day 5 · Sender selection

[Full pilot table](pilot.csv) · [Frozen configuration](../../bench/frozen.json)

Each row of pilot.csv represents 480 loads in ten paired blocks. All 8,640 transfers were verified without origin rescue. The times below are means from invocation to the second animation callback, including channel setup. They are specific to the controlled delay model. The synthetic sender delay is applied to each outgoing binary message. It is not a link capacity measurement.

| Link model | Random | AACE v1 | Probe | Probe chose faster | Probe p95 |
|---|---:|---:|---:|---:|---:|
| Stable | 356.3 ms | 378.3 ms | 351.1 ms | 91.7% | 427.9 ms |
| Reversal after six | 371.4 ms | 375.4 ms | 381.8 ms | 45.0% | 467.1 ms |
| Unpredictable | 373.6 ms | 382.5 ms | 379.4 ms | 51.2% | 456.8 ms |

The frozen rule chose probe for stable links. Random was faster on average after a reversal and with random delays. The alternate trigger requires a drop below half of last goodput. A small effective slowdown can fall short of that threshold, and measurements on the idle sender can become stale. No blanket advantage over random is supported. Disabling exploration increased the stable mean to 362.2 ms. Removing stability and trend together lowered it to 345.8 ms. Neither diagnostic variant was eligible to win. Treat small pilot differences as descriptive.

## Figures

### Demand and activation by resource

![Demand and activation by resource](01-demand.svg)

### Origin requests and payload

![Origin requests and payload](02-origin.svg)

### Latency percentiles

![Latency percentiles](03-latency.svg)

### Verified throughput and control cost

![Verified throughput and control cost](04-control.svg)

### Sender selection after a speed reversal · Day 5 pilot

![Sender selection after a speed reversal · Day 5 pilot](05-reversal.svg)
