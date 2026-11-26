"""Safe, dependency-free smoke tests for Lab 14 checkpoints CP1-CP8."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CP5 = ROOT / "06-lab-complete"
CP7 = CP5 / "benchmark-observability"
CP7_DEV = CP7 / "develop"
CP8 = CP7 / "production"
CHECKPOINTS = tuple(f"CP{i}" for i in range(1, 9))


class Reporter:
    def __init__(self) -> None:
        self.results: list[tuple[str, bool | None]] = []
        self.checkpoint = ""

    def section(self, checkpoint: str, title: str) -> None:
        self.checkpoint = checkpoint
        print(f"\n[{checkpoint}] {title}")

    def check(self, name: str, passed: bool | None, detail: str = "") -> None:
        status = "PASS" if passed is True else "FAIL" if passed is False else "SKIP"
        suffix = f" — {detail}" if detail else ""
        print(f"  {status}: {name}{suffix}")
        self.results.append((self.checkpoint, passed))

    def finish(self) -> int:
        passed = sum(result is True for _, result in self.results)
        failed = sum(result is False for _, result in self.results)
        skipped = sum(result is None for _, result in self.results)
        print(f"\nSummary: {passed} PASS, {failed} FAIL, {skipped} SKIP")
        if skipped:
            print("SKIP means a service, credential, or opt-in test was not configured.")
        return 1 if failed else 0


def http_call(
    url: str,
    method: str = "GET",
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 4,
) -> tuple[int | None, bytes, str]:
    data = None
    request_headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(
        url, data=data, headers=request_headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.read(), ""
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), ""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, b"", str(exc)


def base_url(env_name: str, default: str) -> str:
    return os.getenv(env_name, default).rstrip("/")


def url(base: str, path: str) -> str:
    return f"{base.rstrip('/')}/{path.lstrip('/')}"


def check_http(
    reporter: Reporter,
    name: str,
    target: str,
    expected: int,
    method: str = "GET",
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 4,
) -> tuple[int | None, bytes]:
    status, body, error = http_call(target, method, payload, headers, timeout)
    if status is None:
        reporter.check(name, None, f"not reachable ({error})")
    else:
        reporter.check(name, status == expected, f"HTTP {status}, expected {expected}")
    return status, body


def run_command(
    command: list[str], cwd: Path = ROOT, timeout: int = 900
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(command, 1, "", str(exc))


def python_with(imports: tuple[str, ...]) -> Path | None:
    candidates = [
        Path(os.getenv("LAB14_PYTHON", "")) if os.getenv("LAB14_PYTHON") else None,
        CP7_DEV / ".venv" / "Scripts" / "python.exe",
        CP7_DEV / ".venv" / "bin" / "python",
        CP5 / ".venv" / "Scripts" / "python.exe",
        CP5 / ".venv" / "bin" / "python",
        Path(sys.executable),
    ]
    snippet = "; ".join(f"import {name}" for name in imports)
    for candidate in candidates:
        if candidate is None or not candidate.is_file():
            continue
        result = run_command([str(candidate), "-c", snippet], timeout=15)
        if result.returncode == 0:
            return candidate
    return None


def verify_files(reporter: Reporter, files: list[Path], label: str) -> None:
    missing = [str(path.relative_to(ROOT)) for path in files if not path.is_file()]
    reporter.check(label, not missing, f"missing: {', '.join(missing)}" if missing else "")


def test_cp1(reporter: Reporter) -> None:
    reporter.section("CP1", "Localhost vs production")
    verify_files(
        reporter,
        [
            ROOT / "01-localhost-vs-production" / "develop" / "app.py",
            ROOT / "01-localhost-vs-production" / "production" / "app.py",
        ],
        "develop and production examples exist",
    )
    target = os.getenv("CP1_URL")
    if not target:
        reporter.check("develop API smoke test", None, "set CP1_URL to the running develop app")
        return
    question = urllib.parse.urlencode({"question": "lab14 self test"})
    check_http(
        reporter,
        "develop POST /ask",
        f"{target.rstrip('/')}/ask?{question}",
        200,
        method="POST",
    )
    check_http(reporter, "develop GET /health (expected absent)", url(target, "/health"), 404)


def docker_available() -> bool:
    if not shutil.which("docker"):
        return False
    return run_command(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=20).returncode == 0


def test_cp2(reporter: Reporter) -> None:
    reporter.section("CP2", "Docker images and Compose")
    compose = ROOT / "02-docker" / "production" / "docker-compose.yml"
    verify_files(
        reporter,
        [
            ROOT / "02-docker" / "develop" / "Dockerfile",
            ROOT / "02-docker" / "production" / "Dockerfile",
            compose,
        ],
        "Dockerfiles and Compose file exist",
    )
    if not docker_available():
        reporter.check("Docker image size check", None, "start Docker Desktop")
    else:
        images = (
            ("develop", os.getenv("CP2_IMAGE_DEVELOP", "lab14-cp2-develop:latest"), None),
            ("production", os.getenv("CP2_IMAGE_PRODUCTION", "lab14-cp2-production:latest"), 500),
        )
        for label, image, limit_mb in images:
            result = run_command(
                ["docker", "image", "inspect", "--format", "{{.Size}}", image], timeout=20
            )
            if result.returncode != 0:
                reporter.check(f"{label} image size", None, f"build image {image} first")
                continue
            size_mb = int(result.stdout.strip()) / (1024 * 1024)
            passed = limit_mb is None or size_mb < limit_mb
            reporter.check(
                f"{label} image size",
                passed,
                f"{size_mb:.1f} MiB" + (f" (< {limit_mb} MiB)" if limit_mb else ""),
            )
    target = os.getenv("CP2_URL")
    if target:
        check_http(reporter, "Compose/Nginx GET /health", url(target, "/health"), 200)
    else:
        reporter.check("Compose/Nginx endpoint", None, "set CP2_URL if the stack is running")


def test_cp3(reporter: Reporter, probe_rate_limit: bool) -> None:
    reporter.section("CP3", "API key, JWT, rate limit")
    verify_files(
        reporter,
        [
            ROOT / "04-api-gateway" / "develop" / "app.py",
            ROOT / "04-api-gateway" / "production" / "auth.py",
            ROOT / "04-api-gateway" / "production" / "rate_limiter.py",
            ROOT / "04-api-gateway" / "production" / "cost_guard.py",
        ],
        "security examples exist",
    )
    body = {"question": "Lab 14 self test"}
    api_url = os.getenv("CP3_API_URL", "").rstrip("/")
    if not api_url:
        reporter.check("API key endpoint tests", None, "set CP3_API_URL")
    else:
        check_http(
            reporter, "missing API key returns 401", url(api_url, "/ask"), 401,
            method="POST", payload=body,
        )
        key = os.getenv("CP3_API_KEY")
        if key:
            check_http(
                reporter, "valid API key returns 200", url(api_url, "/ask"), 200,
                method="POST", payload=body, headers={"X-API-Key": key},
            )
        else:
            reporter.check("valid API key returns 200", None, "set CP3_API_KEY; value is never printed")

    jwt_url = os.getenv("CP3_PRODUCTION_URL", "").rstrip("/")
    if not jwt_url:
        reporter.check("JWT endpoint tests", None, "set CP3_PRODUCTION_URL")
        return
    check_http(
        reporter, "missing JWT returns 401", url(jwt_url, "/ask"), 401,
        method="POST", payload=body,
    )
    credentials = {
        "username": os.getenv("CP3_USERNAME", "student"),
        "password": os.getenv("CP3_PASSWORD", "demo123"),
    }
    status, response_body, error = http_call(
        url(jwt_url, "/auth/token"), "POST", credentials, timeout=8
    )
    token = ""
    if status == 200:
        try:
            token = json.loads(response_body).get("access_token", "")
        except (json.JSONDecodeError, AttributeError):
            token = ""
    reporter.check(
        "JWT demo login",
        status == 200 and bool(token),
        f"HTTP {status}" if status is not None else f"not reachable ({error})",
    )
    if not token:
        reporter.check("JWT-authenticated /ask", None, "login did not provide a token")
        return
    auth_headers = {"Authorization": f"Bearer {token}"}
    check_http(
        reporter, "valid JWT returns 200", url(jwt_url, "/ask"), 200,
        method="POST", payload=body, headers=auth_headers, timeout=10,
    )
    if probe_rate_limit:
        statuses: list[int | None] = []
        for _ in range(12):
            status, _, _ = http_call(
                url(jwt_url, "/ask"), "POST", body, auth_headers, timeout=10
            )
            statuses.append(status)
            if status == 429:
                break
        reporter.check(
            "rate limit eventually returns 429",
            429 in statuses,
            f"HTTP sequence: {statuses}",
        )
    else:
        reporter.check(
            "rate limit probe",
            None,
            "opt in with --probe-rate-limit; it consumes the account's quota",
        )


def test_cp4(reporter: Reporter, run_stateless: bool) -> None:
    reporter.section("CP4", "Health, graceful shutdown, stateless scaling")
    verify_files(
        reporter,
        [
            ROOT / "05-scaling-reliability" / "develop" / "app.py",
            ROOT / "05-scaling-reliability" / "production" / "docker-compose.yml",
            ROOT / "05-scaling-reliability" / "production" / "test_stateless.py",
        ],
        "health and scaling examples exist",
    )
    target = base_url("CP4_URL", "http://127.0.0.1:8080")
    check_http(reporter, "GET /health", url(target, "/health"), 200)
    check_http(reporter, "GET /ready", url(target, "/ready"), 200)
    if run_stateless:
        script = ROOT / "05-scaling-reliability" / "production" / "test_stateless.py"
        if target != "http://127.0.0.1:8080":
            reporter.check(
                "stateless integration test", None,
                "test_stateless.py targets localhost:8080; use that port to run it",
            )
        else:
            result = run_command([sys.executable, str(script)], cwd=script.parent, timeout=60)
            reporter.check(
                "test_stateless.py",
                result.returncode == 0,
                result.stdout.strip().splitlines()[-1] if result.stdout.strip()
                else result.stderr.strip()[-300:],
            )
    else:
        reporter.check(
            "stateless integration test",
            None,
            "opt in with --run-cp4-stateless; requires the 3-agent Compose stack",
        )


def test_cp5(reporter: Reporter, full_cp5: bool) -> None:
    reporter.section("CP5", "Production-ready final project")
    verify_files(
        reporter,
        [
            CP5 / "check_production_ready.py",
            CP5 / "Dockerfile",
            CP5 / "docker-compose.yml",
            CP5 / ".dockerignore",
            CP5 / ".env.example",
            CP5 / "app" / "main.py",
            CP5 / "app" / "auth.py",
            CP5 / "app" / "rate_limiter.py",
            CP5 / "app" / "cost_guard.py",
        ],
        "Part 6 implementation files exist",
    )
    if not full_cp5:
        reporter.check(
            "official production checker",
            None,
            "run --only CP5 --full-cp5 for the full checker and Docker build",
        )
        return
    python = python_with(("fastapi", "uvicorn"))
    if python is None:
        reporter.check(
            "official production checker",
            None,
            "install 06-lab-complete/requirements.txt or set LAB14_PYTHON",
        )
        return
    result = run_command(
        [str(python), "-X", "utf8", str(CP5 / "check_production_ready.py")],
        cwd=CP5,
        timeout=1200,
    )
    summary = next(
        (line.strip() for line in result.stdout.splitlines() if "Result:" in line),
        f"checker exit code {result.returncode}",
    )
    reporter.check("official production checker", result.returncode == 0, summary)


def test_cp6(reporter: Reporter) -> None:
    reporter.section("CP6", "Cloud deployment")
    verify_files(
        reporter,
        [
            CP5 / "railway.toml",
            ROOT / "03-cloud-deployment" / "production-cloud-run" / "cloudbuild.yaml",
            ROOT / "03-cloud-deployment" / "production-cloud-run" / "service.yaml",
        ],
        "Railway and Cloud Run configuration files exist",
    )
    public_url = os.getenv("CP6_PUBLIC_URL", "").rstrip("/")
    if not public_url:
        reporter.check(
            "public deployment smoke tests",
            None,
            "deploy first, then set CP6_PUBLIC_URL and CP6_API_KEY",
        )
        return
    check_http(reporter, "public GET /health", url(public_url, "/health"), 200)
    check_http(reporter, "public GET /ready", url(public_url, "/ready"), 200)
    body = {"question": "Lab 14 deployment self test"}
    check_http(
        reporter, "public /ask without key returns 401", url(public_url, "/ask"), 401,
        method="POST", payload=body,
    )
    key = os.getenv("CP6_API_KEY")
    if key:
        check_http(
            reporter, "public /ask with key returns 200", url(public_url, "/ask"), 200,
            method="POST", payload=body, headers={"X-API-Key": key}, timeout=15,
        )
    else:
        reporter.check("public /ask with key returns 200", None, "set CP6_API_KEY")


def run_cp7_benchmarks(reporter: Reporter, v1_url: str, v2_url: str) -> None:
    python = python_with(("httpx", "prometheus_client"))
    if python is None:
        reporter.check(
            "CP7 benchmark and eval",
            None,
            "install develop/requirements.txt or set LAB14_PYTHON",
        )
        return
    reports = CP7_DEV / "reports" / "self-test"
    reports.mkdir(parents=True, exist_ok=True)
    load = run_command(
        [
            str(python), str(CP7_DEV / "load_test.py"),
            "--url", v2_url, "--requests", "30", "--concurrency", "3",
            "--slo-p95-ms", "2500", "--slo-error-rate", "0.2",
            "--out", str(reports / "load_smoke.json"),
        ],
        cwd=CP7_DEV,
        timeout=180,
    )
    reporter.check(
        "CP7 load-test smoke run",
        load.returncode == 0,
        "report saved to reports/self-test/load_smoke.json"
        if load.returncode == 0 else load.stderr.strip()[-300:],
    )
    baseline = reports / "eval_v1_smoke.json"
    eval_v1 = run_command(
        [
            str(python), str(CP7_DEV / "eval" / "run_eval.py"),
            "--url", v1_url, "--min-accuracy", "0",
            "--out", str(baseline),
        ],
        cwd=CP7_DEV,
        timeout=300,
    )
    reporter.check(
        "CP7 v1 baseline eval",
        eval_v1.returncode == 0,
        f"report saved to {baseline.relative_to(ROOT)}"
        if eval_v1.returncode == 0 else eval_v1.stderr.strip()[-300:],
    )
    eval_v2 = run_command(
        [
            str(python), str(CP7_DEV / "eval" / "run_eval.py"),
            "--url", v2_url, "--min-accuracy", "1.0",
            "--baseline", str(baseline),
            "--out", str(reports / "eval_v2_smoke.json"),
        ],
        cwd=CP7_DEV,
        timeout=300,
    )
    reporter.check(
        "CP7 v2 eval reaches 100% without regression",
        eval_v2.returncode == 0,
        "report saved to reports/self-test/eval_v2_smoke.json"
        if eval_v2.returncode == 0 else eval_v2.stderr.strip()[-300:],
    )


def test_cp7(reporter: Reporter, run_benchmarks: bool) -> None:
    reporter.section("CP7", "Local metrics, load test, quality evaluation")
    dataset = CP7_DEV / "eval" / "golden_dataset.jsonl"
    verify_files(
        reporter,
        [
            CP7_DEV / "app.py",
            CP7_DEV / "load_test.py",
            CP7_DEV / "eval" / "run_eval.py",
            dataset,
        ],
        "benchmark and evaluation files exist",
    )
    try:
        records = [
            json.loads(line)
            for line in dataset.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        reporter.check("golden dataset is valid JSONL", bool(records), f"{len(records)} cases")
    except (OSError, json.JSONDecodeError) as exc:
        reporter.check("golden dataset is valid JSONL", False, str(exc))

    v1_url = base_url("CP7_V1_URL", "http://127.0.0.1:8001")
    v2_url = base_url("CP7_V2_URL", "http://127.0.0.1:8002")
    for label, target in (("v1", v1_url), ("v2", v2_url)):
        status, body, _ = http_call(url(target, "/metrics"))
        if status is None:
            reporter.check(f"{label} GET /metrics", None, "start the matching CP7 agent")
        else:
            text = body.decode("utf-8", "replace")
            reporter.check(
                f"{label} GET /metrics",
                status == 200 and "http_requests_total" in text,
                f"HTTP {status}",
            )
    if run_benchmarks:
        run_cp7_benchmarks(reporter, v1_url, v2_url)
    else:
        reporter.check(
            "load test and eval run",
            None,
            "opt in with --run-cp7; requires v1/v2 agents and CP7 dependencies",
        )


def test_cp8(reporter: Reporter, run_alert_tests: bool) -> None:
    reporter.section("CP8", "Prometheus, Grafana, Jaeger, Locust")
    verify_files(
        reporter,
        [
            CP8 / "docker-compose.yml",
            CP8 / "prometheus" / "prometheus.yml",
            CP8 / "prometheus" / "alert_rules.yml",
            CP8 / "prometheus" / "alert_rules_test.yml",
            CP8 / "grafana" / "dashboards" / "agent-overview.json",
            CP8 / "locust" / "locustfile.py",
        ],
        "observability stack and alert tests exist",
    )
    if docker_available():
        compose = run_command(
            ["docker", "compose", "-f", str(CP8 / "docker-compose.yml"), "config", "--quiet"],
            cwd=CP8,
            timeout=30,
        )
        reporter.check(
            "Docker Compose config",
            compose.returncode == 0,
            compose.stderr.strip()[-300:] if compose.returncode else "",
        )
    else:
        reporter.check("Docker Compose config", None, "start Docker Desktop")

    base = base_url("CP8_AGENT_URL", "http://127.0.0.1:8080")
    service_targets = (
        ("Agent/Nginx", base, "/health"),
        ("Grafana", os.getenv("CP8_GRAFANA_URL", "http://127.0.0.1:3000/api/health"), ""),
        ("Prometheus", os.getenv("CP8_PROMETHEUS_URL", "http://127.0.0.1:9090/-/healthy"), ""),
        ("Jaeger", os.getenv("CP8_JAEGER_URL", "http://127.0.0.1:16686/"), ""),
        ("Locust", os.getenv("CP8_LOCUST_URL", "http://127.0.0.1:8089/"), ""),
    )
    statuses: dict[str, int | None] = {}
    for name, target, path in service_targets:
        status, _, _ = http_call(url(target, path) if path else target)
        statuses[name] = status
        reporter.check(
            f"{name} endpoint",
            status == 200 if status is not None else None,
            f"HTTP {status}" if status is not None else "start the CP8 Compose stack",
        )

    if statuses["Agent/Nginx"] == 200:
        api_key = os.getenv("CP8_API_KEY", os.getenv("AGENT_API_KEY", "day14-lab-key"))
        body = {"question": "observability smoke test"}
        check_http(
            reporter, "Nginx blocks external /metrics", url(base, "/metrics"), 404
        )
        check_http(
            reporter, "/ask without key returns 401", url(base, "/ask"), 401,
            method="POST", payload=body,
        )
        check_http(
            reporter, "/ask with configured key returns 200", url(base, "/ask"), 200,
            method="POST", payload=body, headers={"X-API-Key": api_key}, timeout=15,
        )
    else:
        reporter.check("agent auth and metrics probes", None, "agent/Nginx is not running")

    if run_alert_tests:
        if not docker_available():
            reporter.check("promtool alert-rule tests", None, "Docker is unavailable")
        else:
            command = [
                "docker", "run", "--rm",
                "-v", f"{CP8 / 'prometheus'}:/p",
                "--entrypoint", "promtool",
                "prom/prometheus:v3.16.0",
                "test", "rules", "/p/alert_rules_test.yml",
            ]
            result = run_command(command, cwd=CP8, timeout=180)
            reporter.check(
                "promtool alert-rule tests",
                result.returncode == 0,
                result.stdout.strip()[-300:] if result.returncode == 0
                else result.stderr.strip()[-300:],
            )
    else:
        reporter.check(
            "promtool alert-rule tests",
            None,
            "opt in with --run-cp8-alert-tests",
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Safe CP1-CP8 smoke tests; see LAB14_COMPLETE_GUIDE_VI.md."
    )
    parser.add_argument("--only", choices=CHECKPOINTS, action="append", help="run selected CP only")
    parser.add_argument("--probe-rate-limit", action="store_true",
                        help="send requests until CP3 returns 429; consumes user quota")
    parser.add_argument("--run-cp4-stateless", action="store_true",
                        help="run test_stateless.py against the 3-agent stack at localhost:8080")
    parser.add_argument("--full-cp5", action="store_true",
                        help="run the official CP5 checker, including Docker build/stop")
    parser.add_argument("--run-cp7", action="store_true",
                        help="run a small load test and v1/v2 eval; requires both agents")
    parser.add_argument("--run-cp8-alert-tests", action="store_true",
                        help="run promtool tests in Docker")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    selected = set(args.only or CHECKPOINTS)
    reporter = Reporter()
    runners = {
        "CP1": lambda: test_cp1(reporter),
        "CP2": lambda: test_cp2(reporter),
        "CP3": lambda: test_cp3(reporter, args.probe_rate_limit),
        "CP4": lambda: test_cp4(reporter, args.run_cp4_stateless),
        "CP5": lambda: test_cp5(reporter, args.full_cp5),
        "CP6": lambda: test_cp6(reporter),
        "CP7": lambda: test_cp7(reporter, args.run_cp7),
        "CP8": lambda: test_cp8(reporter, args.run_cp8_alert_tests),
    }
    for checkpoint in CHECKPOINTS:
        if checkpoint in selected:
            runners[checkpoint]()
    return reporter.finish()


if __name__ == "__main__":
    raise SystemExit(main())
