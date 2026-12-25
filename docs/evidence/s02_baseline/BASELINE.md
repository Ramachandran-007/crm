# Performance baseline: S01 against S02, 2026-12-25

These are first measurements on one development machine. They are not limits, and no pass mark is proposed.

## Result

- **POST /v1/goals.** S02 was a little slower than S01, but these runs do not settle by how much. With 1 client S02's median was higher in all five rounds, by 3% to 16%. With 8 clients the difference went from 2% faster to 14% slower. The same version varies by about 20% from round to round, which is more than the difference.
- **Pause command.** About as slow as a POST with 1 client: 14.8 to 20.1 ms.
- **Relay throughput.** One relay process delivered 75 to 90 events per second from a backlog.
- **Relay delay.** About half a second from commit to delivery, and about one second at worst. This follows from the relay's default poll interval of 1 s, not from the work itself.

## Request times

Times are in ms. Each cell is the median of five rounds, with the lowest and highest round in brackets. Each round sent 1000 requests per row, so a row stands for 5000 requests.

| Request | Version | Clients | Median | p95 | Requests per second |
|---|---|---|---|---|---|
| POST /v1/goals | S01 | 1 | 15.1 (13.6 to 16.7) | 19.7 (18.3 to 21.3) | 66 (59 to 72) |
| POST /v1/goals | S02 | 1 | 17.3 (14.0 to 17.9) | 21.7 (19.1 to 26.8) | 58 (54 to 69) |
| POST /v1/goals | S01 | 8 | 94.7 (84.4 to 101.2) | 118.8 (107.4 to 126.4) | 84 (79 to 94) |
| POST /v1/goals | S02 | 8 | 101.0 (85.5 to 106.0) | 126.4 (109.9 to 130.6) | 78 (76 to 93) |
| Pause command | S02 | 1 | 19.7 (14.8 to 20.1) | 24.7 (19.8 to 26.0) | 50 (50 to 66) |
| Pause command | S02 | 8 | 112.0 (96.4 to 116.7) | 141.1 (125.3 to 147.7) | 71 (68 to 82) |
| Event read, 2 events | S02 | 1 | 9.2 (8.1 to 9.7) | 12.6 (11.4 to 13.6) | 106 (101 to 121) |
| Event read, 2 events | S02 | 8 | 62.2 (55.9 to 69.7) | 81.8 (73.9 to 91.7) | 127 (114 to 141) |

S02 divided by S01, round by round:

| Measure | Rounds 1 to 5 |
|---|---|
| POST median, 1 client | 1.16, 1.15, 1.03, 1.03, 1.07 |
| POST p95, 1 client | 1.39, 1.09, 1.05, 1.09, 1.03 |
| POST median, 8 clients | 0.98, 1.14, 1.01, 1.10, 1.05 |
| POST p95, 8 clients | 1.00, 1.13, 1.02, 1.10, 1.02 |

With 8 clients the requests per second rise much less than eightfold, and each request takes longer. One API process is close to its limit there, on a machine it shares with the clients and PostgreSQL.

## Relay (S02 only)

| Measure | Events per round | Result: median of five rounds (lowest to highest) |
|---|---|---|
| Draining a backlog, one `revenueos-relay --once` | 4400 | 82.5 (74.6 to 89.9) events per second |
| Delay from commit to delivery, median | 300 | 505 (504 to 512) ms |
| Delay, p95 | 300 | 966 (964 to 969) ms |
| Delay, longest | 300 | 1022 (1018 to 1024) ms |

- **Backlog.** 2200 goals of two tenants, two events each. The rate runs from the first to the last delivery.
- **Delay.** The relay was already running and idle, and goals arrived one at a time, 10 per second. The delay is the commit time of the consumer's inbox row minus the commit time of the event's ledger row, both taken from PostgreSQL.
- **Settings.** The relay's defaults: batch 5, at most 3 per tenant, poll interval 1000 ms.

## Spread

| Round | Order | S01 POST, 1 client | S02 POST, 1 client | S01 POST, 8 clients | S02 POST, 8 clients | Pause, 1 client | Event read, 1 client | Relay events per second | Relay delay |
|---|---|---|---|---|---|---|---|---|---|
| 1 | S01, S02 | 15.0 | 17.5 | 97.4 | 95.4 | 18.0 | 9.2 | 82.5 | 505 |
| 2 | S02, S01 | 15.1 | 17.3 | 88.3 | 101.0 | 19.7 | 9.2 | 83.1 | 505 |
| 3 | S01, S02 | 13.6 | 14.0 | 84.4 | 85.5 | 14.8 | 8.1 | 89.9 | 512 |
| 4 | S02, S01 | 15.6 | 16.1 | 94.7 | 104.0 | 20.1 | 9.4 | 82.0 | 504 |
| 5 | S01, S02 | 16.7 | 17.9 | 101.2 | 106.0 | 19.9 | 9.7 | 74.6 | 504 |

The columns are medians in ms, except the relay rate. For request medians and relay throughput, the highest and lowest round are 18% to 27% apart. For the relay delay they are 2% apart. Round 3 was the fastest round for both versions and round 5 among the slowest, so much of the spread comes from the machine and not from the version.

## How it was measured

- **Versions.** S01 at `4b242b7` and S02 at `3270c89`, each in its own git worktree with its own environment from its own `uv.lock`. The third-party packages are the same in both.
- **Machine.** Virtual machine (KVM), 4 CPUs (Intel Xeon, 2.10 GHz), 15 GiB memory, Linux 6.18.44, Docker 29.9.3, Python 3.13.18, PostgreSQL 17.12 in Docker with its default settings.
- **Each round.** A fresh, empty throwaway database for each version, one API process with default settings (pool of 5 connections), 200 warm-up goals, then the measurement. The versions ran one after the other, and the order turned round after every round.
- **Clients.** Separate processes on the same machine, each with one kept-open connection. A stopwatch around each request gives the time, so it includes the client.
- **Checks.** Every answer had the expected status, and every event was delivered; otherwise the script stops.
- **When.** 14:07 to 14:28 UTC, with gate runs held back. The script looked for other test runs and other containers every 2 seconds and found none. It does not see other kinds of load, and `revenueos-local-postgres-1` was running throughout.
- **One setting differs from the default.** `track_commit_timestamp` was on in PostgreSQL, for both versions, because the relay delay needs it.

Command, with the script `tests/perf/baseline.py` (sha256 `9df29d90b555`):

```
python3 tests/perf/baseline.py --tree s01=<worktree of 4b242b7> --tree s02=<worktree of 3270c89> --rounds 5 --out raw.json
```

All numbers of all rounds: `raw.json` in this folder (sha256 `9ef37602850b`).

## Check by the orchestrator

- The two tables of results and the round-by-round ratios were recomputed from `raw.json`, and they match.
- **One overlap, before the measuring began.** A run of the S02 demo ended at 14:08:03 UTC, and round 1 started at 14:07:55. The script starts to look for other work once its own database and API are up, and it saw none from then on. So the overlap fell in the set-up of round 1 and not in a timed part.
- The measured S02 commit is `3270c89`. Later commits are not measured here.
