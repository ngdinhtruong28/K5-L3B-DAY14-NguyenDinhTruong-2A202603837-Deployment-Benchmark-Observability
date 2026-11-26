# Lab 14 — Benchmark & Observability Report

## Scope and environment

- CP7 tests ran in a Linux `python:3.11-slim` container with the local mock LLM.
- CP8 ran locally with Docker Compose; agent replicas were verified before each Locust run.
- Each CP8 Locust run used 5 users for 30 seconds. These are smoke tests, not statistically sufficient capacity benchmarks.
- CP6 was deployed to Railway; the public URL and deployment checks are documented in `DEPLOYMENT.md`. The benchmark results below are local mock-based measurements, not cloud performance claims.

## CP7 — Agent evaluation

| Version | Accuracy | Correct | Avg tokens/request | Total cost | Cost/correct |
|---|---:|---:|---:|---:|---:|
| v1 | 4.35% | 1/23 | 57.6 | $0.000411 | $0.00041055 |
| v2 | 100% | 23/23 | 113.7 | $0.000790 | $0.00003436 |
| v2 after knowledge-base fix | 100% | 23/23 | 113.7 | $0.000790 | $0.00003436 |

The knowledge-base fix resolved missing matches for `security-02` and `scaling-03`. The updated eval passed all 23 questions without regression against the v2 baseline.

## CP7 — Concurrency load test

Each run sent 300 requests with `MOCK_ERROR_RATE=0`. The configured load-test SLO is p95 ≤ 500 ms and error rate ≤ 2%.

| Concurrency | RPS | p50 | p95 | p99 | Error rate | SLO |
|---:|---:|---:|---:|---:|---:|---|
| 1 | 4.28 | 188.2 ms | 217.4 ms | 1696.2 ms | 0% | Pass |
| 10 | 39.29 | 192.1 ms | 221.8 ms | 1694.5 ms | 0% | Pass |
| 50 | 102.31 | 202.8 ms | 297.4 ms | 1727.2 ms | 0% | Pass |
| 100 | 45.74 | 657.9 ms | 4370.0 ms | 4916.5 ms | 0% | Fail — p95 |

At concurrency 100, latency rose sharply and throughput fell below the concurrency-50 run, indicating saturation under this test configuration.

## CP7 — Injected slow-request rate

Each run sent 300 requests at concurrency 20.

| `MOCK_SLOW_RATE` | Avg | p95 | p99 | Error rate | p95 SLO |
|---:|---:|---:|---:|---:|---|
| 0 | 191.3 ms | 219.1 ms | 235.0 ms | 0% | Pass |
| 0.03 | 209.5 ms | 221.3 ms | 1658.7 ms | 0% | Pass |
| 0.1 | 353.5 ms | 1691.3 ms | 1709.4 ms | 0% | Fail |

## CP8 — Locust replica smoke tests

| Agent replicas | `/ask` requests | Total requests | Failures | Average latency | p95 | p99 | Requests/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 90 | 95 | 0 | 276.6 ms | 1700 ms | 2300 ms | 3.26 |
| 3 | 84 | 97 | 0 | 198.4 ms | 230 ms | 1700 ms | 3.38 |

The 30-second, 5-user runs are too small to support claims about linear capacity gains. Both completed without request failures. CSV output is in `06-lab-complete/benchmark-observability/production/benchmark-results/`.

## CP8 — Dashboard, traces, and alert tests

- Grafana provisioned the Day 14 dashboard. The saved dashboard screenshot shows 1 agent instance up at capture time; the Locust CSVs separately record the 1- and 3-replica smoke tests.
- Jaeger search returned 20 `observable-agent` traces after request traffic.
- `promtool test rules` succeeded for these scenarios: 10% error rate fires `AgentHighErrorRate`; 1% does not fire it; a down agent fires `AgentInstanceDown`.
- `self_test_lab14.py --only CP8 --run-cp8-alert-tests`: **11 passed, 0 failed, 0 skipped**.
- The saved `prometheus-alert-firing.png` currently shows only `AgentInstanceDown` firing; it does not yet satisfy the submission requirement for a screenshot with at least two alerts firing. Re-capture it during a live alert experiment and record both firing times before submission.

## Reproduction

From the repository root in PowerShell:

```powershell
python -X utf8 .\self_test_lab14.py --only CP7 --run-cp7
python -X utf8 .\self_test_lab14.py --only CP8 --run-cp8-alert-tests
```

For the CP8 stack, start Docker Desktop and run:

```powershell
$cp8 = ".\06-lab-complete\benchmark-observability\production"
docker compose -p k5-day14-observability -f "$cp8\docker-compose.yml" up -d --build --scale agent=1
```
