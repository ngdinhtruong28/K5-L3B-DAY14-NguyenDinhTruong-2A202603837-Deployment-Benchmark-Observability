# Lab 14 — Deployment, Benchmark & Observability

Hướng dẫn này đi qua CP0–CP8, giải thích mục tiêu từng phần, lệnh chạy trên Windows PowerShell, cách kiểm chứng và giới hạn của các bài test tự động. Nội dung kết quả đã đo được ở CP1–CP5 nằm trong [MISSION_ANSWERS.md](MISSION_ANSWERS.md); không dùng số mẫu trong tài liệu làm kết quả thực nghiệm.

## Mục tiêu toàn bài

Lab chuyển một AI agent từ ứng dụng chỉ chạy trên máy cá nhân thành dịch vụ có thể đóng gói, bảo vệ, mở rộng, triển khai và quan sát:

1. **CP1 — Localhost vs production:** nhận diện cấu hình và hành vi không phù hợp production.
2. **CP2 — Docker:** đóng gói agent, giảm image bằng multi-stage build và điều phối service.
3. **CP3 — API security:** xác thực API key/JWT, giới hạn tốc độ và chi phí.
4. **CP4 — Reliability:** health/readiness, graceful shutdown, Redis và load balancing.
5. **CP5 — Final project:** ráp các phần trên thành agent production-ready.
6. **CP6 — Cloud deployment:** deploy Part 6 lên Railway hoặc Render; đọc pipeline Cloud Run.
7. **CP7 — Benchmark local:** đo latency/throughput, chấm chất lượng và ngăn regression.
8. **CP8 — Observability:** dùng Prometheus, Grafana, Jaeger và Locust để theo dõi hệ thống.

## Bắt đầu nhanh

Chạy các lệnh từ thư mục gốc repo trong PowerShell:

```powershell
python --version
docker compose version
python -X utf8 .\self_test_lab14.py
```

`self_test_lab14.py` chỉ dùng Python standard library để chạy các smoke test mặc định. Kết quả `SKIP` có nghĩa service hoặc thông tin cấu hình chưa được cung cấp; script không tự deploy, không tự dừng service, và không in API key/JWT. Các kiểm tra có side effect hoặc tốn tài nguyên cần bật bằng flag riêng.

```powershell
# Chỉ chạy một checkpoint
python -X utf8 .\self_test_lab14.py --only CP4

# Test đầy đủ CP5: checker chính thức sẽ build và chạy Docker
python -X utf8 .\self_test_lab14.py --only CP5 --full-cp5

# Chạy integration test stateless; yêu cầu stack CP4 có sẵn ở localhost:8080
python -X utf8 .\self_test_lab14.py --only CP4 --run-cp4-stateless

# Chạy load smoke test và eval v1/v2; yêu cầu hai agent CP7 đang chạy
python -X utf8 .\self_test_lab14.py --only CP7 --run-cp7

# Chạy unit test cho Prometheus alert rules bằng Docker
python -X utf8 .\self_test_lab14.py --only CP8 --run-cp8-alert-tests

# CP3: thử rate limit thật; sẽ tiêu thụ quota của tài khoản
python -X utf8 .\self_test_lab14.py --only CP3 --probe-rate-limit
```

### Cấu hình tùy chọn cho self-test

Đặt các biến trong phiên PowerShell hiện tại; không ghi key vào file hoặc commit:

```powershell
$env:CP1_URL = 'http://127.0.0.1:18001'
$env:CP2_URL = 'http://127.0.0.1:18002'
$env:CP3_API_URL = 'http://127.0.0.1:18004'
$env:CP3_API_KEY = Read-Host 'API key CP3'
$env:CP3_PRODUCTION_URL = 'http://127.0.0.1:18005'
$env:CP4_URL = 'http://127.0.0.1:8080'
$env:CP6_PUBLIC_URL = Read-Host 'Public URL'
$env:CP6_API_KEY = Read-Host 'API key trên cloud'
```

`CP3_USERNAME` và `CP3_PASSWORD` mặc định dùng tài khoản demo trong lab. Có thể đặt lại nếu môi trường của bạn dùng tài khoản khác. URL CP7/CP8 mặc định là các cổng local ghi bên dưới; đổi bằng `CP7_V1_URL`, `CP7_V2_URL`, `CP8_AGENT_URL`, `CP8_GRAFANA_URL`, `CP8_PROMETHEUS_URL`, `CP8_JAEGER_URL` và `CP8_LOCUST_URL`.

---

## CP0 — Môi trường

**Cần có:** Python 3.11+, Docker Desktop đang chạy và PowerShell. Mọi lệnh Docker phải chạy từ thư mục tương ứng với Compose file.

```powershell
docker run --rm hello-world
```

Nếu Python trong môi trường hiện tại thiếu package, cài requirements của đúng phần lab trước khi chạy phần đó. CP1–CP5 có câu trả lời và kết quả kiểm thử hiện tại trong [MISSION_ANSWERS.md](MISSION_ANSWERS.md).

## CP1 — Localhost vs production

**Ý chính:** code chạy được trên laptop chưa đồng nghĩa sẵn sàng production. Cần chuyển cấu hình sang environment, không để lộ secret, bind interface/cổng phù hợp, có health endpoint và shutdown an toàn.

**Tự thử:** chạy app develop theo hướng dẫn trong `01-localhost-vs-production/develop/`, rồi đặt `CP1_URL`. Bản develop hiện tại dùng `POST /ask?question=...`; `/health` không được cài nên kết quả mong đợi là 404. So sánh với bản production và trả lời các anti-pattern trong [MISSION_ANSWERS.md](MISSION_ANSWERS.md).

```powershell
$env:CP1_URL = 'http://127.0.0.1:18001'
python -X utf8 .\self_test_lab14.py --only CP1
```

## CP2 — Docker

**Ý chính:** Docker image đóng gói runtime và dependencies. Copy `requirements.txt` trước source giúp cache lại layer dependencies; multi-stage build không mang compiler/build tools vào image runtime.

```powershell
# Từ gốc repo
docker build -f .\02-docker\develop\Dockerfile -t lab14-cp2-develop:latest .
docker build -f .\02-docker\production\Dockerfile -t lab14-cp2-production:latest .
docker image ls lab14-cp2-develop lab14-cp2-production
```

Để kiểm tra Compose, chuyển vào `02-docker/production`, chạy `docker compose up --build`, rồi thử `/health` và `/ask` qua Nginx. Dừng đúng stack bằng `docker compose down`.

```powershell
$env:CP2_URL = 'http://127.0.0.1'
python -X utf8 .\self_test_lab14.py --only CP2
```

Self-test đọc size từ Docker image đã build; nếu image chưa tồn tại, kết quả sẽ là `SKIP`, không tự build thay bạn.

## CP3 — API security

**Ý chính:**

- API key là secret cố định, phải rotate khi lộ; JWT là token có chữ ký và thời hạn.
- Rate limit chặn tốc độ gọi; cost guard chặn chi tiêu. Hai cơ chế giải quyết hai rủi ro khác nhau.
- Rate limiter của ví dụ CP3 lưu trong RAM; Part 6 chuyển state quan trọng sang Redis để hoạt động giữa nhiều instance.

Chạy API key app và JWT app trong hai terminal theo `04-api-gateway/README.md`. Sau đó đặt URL và key rồi chạy:

```powershell
$env:CP3_API_URL = 'http://127.0.0.1:18004'
$env:CP3_API_KEY = Read-Host 'API key CP3'
$env:CP3_PRODUCTION_URL = 'http://127.0.0.1:18005'
python -X utf8 .\self_test_lab14.py --only CP3
```

Script xác nhận request không có key/token bị từ chối, login demo hoạt động và request có credential hợp lệ được chấp nhận. `--probe-rate-limit` gửi thêm request đến khi nhận 429; dùng riêng trong môi trường demo vì thao tác này tiêu thụ quota.

## CP4 — Scaling & reliability

**Ý chính:** `/health` là liveness (process còn sống); `/ready` là readiness (instance nhận traffic được chưa). Khi shutdown, Uvicorn dừng nhận request mới và đợi request đang xử lý. Nhiều instance không được giữ conversation state riêng trong RAM; Redis cung cấp state dùng chung.

```powershell
Set-Location .\05-scaling-reliability\production
docker compose -p k5-day14-scaling up -d --build --scale agent=3
python .\test_stateless.py
docker compose -p k5-day14-scaling down
Set-Location ..\..
```

Self-test mặc định gọi `/health` và `/ready` tại cổng 8080. Tùy chọn `--run-cp4-stateless` chạy `test_stateless.py`; nó tạo conversation và gửi nhiều request, nhưng không dừng instance. Kiểm tra graceful shutdown bằng `docker stop` riêng trên container thử nghiệm; đừng gửi signal đến process đang phục vụ công việc thật.

## CP5 — Production-ready agent

**Ý chính:** Part 6 tập hợp Docker multi-stage, non-root, healthcheck, environment config, API key, Redis-backed rate limit/cost guard, JSON logging, readiness và deploy config.

```powershell
Set-Location .\06-lab-complete
python -m pip install -r .\requirements.txt
python -X utf8 .\check_production_ready.py
Set-Location ..
```

`self_test_lab14.py --only CP5 --full-cp5` gọi checker chính thức. Trên Windows, checker có thể không thực hiện bài test SIGTERM trực tiếp; ghi rõ điều đó thay vì khẳng định `PASS 12/12`. Kết quả Docker stop và test signal trên Linux là hai bằng chứng bổ sung riêng.

## CP6 — Cloud deployment

**Ý chính:** deploy `06-lab-complete/`, không deploy app mẫu ở `03-cloud-deployment/`. Railway đọc `railway.toml`; Render đọc `render.yaml`. Secret phải đặt trong dashboard/secret store, không commit vào source. `cloudbuild.yaml` mô tả pipeline Cloud Build: test → build → push image → deploy Cloud Run.

**Railway, từ PowerShell:**

```powershell
Set-Location .\06-lab-complete
railway login
# Dự án mới: thay lệnh railway link bên dưới bằng railway init
railway link
railway up
railway domain
Set-Location ..
```

Trên Railway, tạo Redis service trước rồi đặt `REDIS_URL` của agent trỏ tới Redis; đặt `AGENT_API_KEY` trong tab Variables (không đưa secret vào command history, chat hoặc file). Chỉ chạy **một** trong `railway init` (dự án mới) hoặc `railway link` (dự án đã có), sau đó chạy `railway up` từ `06-lab-complete/`. Cấu hình dùng Dockerfile, start command `uvicorn app.main:app` và readiness check `/ready`; nếu log báo `uvicorn main:app`, bạn đang dùng sai service/thư mục hoặc Railway chưa nhận config.

Sau khi có domain, đặt `$env:CP6_PUBLIC_URL` và `$env:CP6_API_KEY`, rồi từ gốc repo chạy `python -X utf8 .\self_test_lab14.py --only CP6`. Script kiểm tra `/health`, `/ready`, `/ask` không key (401) và có key (200). Chưa có URL thì CP6 runtime bị `SKIP`; không thể xác nhận deployment chỉ bằng file config.

## CP7 — Benchmark và quality gate

**Ý chính:**

- Load test đo RPS, error rate và p50/p95/p99; percentile thể hiện tail latency tốt hơn average.
- Eval dùng golden dataset cố định để đo accuracy và phát hiện regression trước deploy.
- Metric `agent_question_length_chars` là Histogram; không dùng nội dung câu hỏi làm label vì cardinality cao.

Cài dependency và chạy hai agent trong hai terminal:

```powershell
Set-Location .\06-lab-complete\benchmark-observability\develop
python -m pip install -r .\requirements.txt
```

Terminal 1:

```powershell
$env:AGENT_VERSION = 'v1'
$env:PORT = '8001'
python .\app.py
```

Terminal 2:

```powershell
$env:AGENT_VERSION = 'v2'
$env:PORT = '8002'
python .\app.py
```

Terminal thứ ba chạy load matrix và eval. Các report dùng tên riêng để không ghi đè file đã có:

```powershell
New-Item -ItemType Directory -Force .\reports | Out-Null
foreach ($c in @(1, 10, 50, 100)) {
    python .\load_test.py --url http://127.0.0.1:8002 --requests 300 `
      --concurrency $c --out ".\reports\load_v2_c$($c).json"
}
python .\eval\run_eval.py --url http://127.0.0.1:8001 --min-accuracy 0 `
  --out .\reports\eval_v1.json
python .\eval\run_eval.py --url http://127.0.0.1:8002 --baseline .\reports\eval_v1.json `
  --min-accuracy 1.0 --out .\reports\eval_v2.json
```

Để so sánh `MOCK_SLOW_RATE=0`, `0.03`, `0.1`, dừng rồi khởi động lại v2 với từng giá trị; chạy cùng số request/concurrency và ghi report khác nhau. Mọi số trong báo cáo phải lấy từ JSON thật. Các thiếu sót ban đầu của dataset (`security-02`, `scaling-03`) đã được bổ sung vào knowledge base của bản develop. CI quality gate nằm trong `.github/workflows/eval.yml`.

```powershell
# Smoke test nhanh (ít request hơn matrix đầy đủ)
python -X utf8 ..\..\..\self_test_lab14.py --only CP7 --run-cp7
```

## CP8 — Observability stack

**Ý chính:** Prometheus pull metrics; Grafana hiển thị traffic, errors, latency và saturation; OpenTelemetry/Jaeger giúp lần theo spans; JSON logs có trace ID để nối log với trace. Locust tạo tải. Alert có trạng thái inactive → pending → firing, và rule cần được test như code.

```powershell
Set-Location .\06-lab-complete\benchmark-observability\production
docker compose -p k5-day14-observability up -d --build --scale agent=1
docker compose -p k5-day14-observability ps
```

| Service | URL |
|---|---|
| Agent qua Nginx | http://127.0.0.1:8080 |
| Grafana | http://127.0.0.1:3000 |
| Prometheus | http://127.0.0.1:9090 |
| Jaeger | http://127.0.0.1:16686 |
| Locust | http://127.0.0.1:8089 |

Agent lab mặc định dùng key `day14-lab-key`; chỉ dùng key demo này trong stack local. Tạo traffic qua Locust và xem `/health`, traces, dashboard. Nginx phải chặn `/metrics` khỏi client bên ngoài; Prometheus scrape trực tiếp từ agent bên trong Docker network.

Kiểm thử alert rules:

```powershell
python -X utf8 ..\..\..\self_test_lab14.py --only CP8 --run-cp8-alert-tests
```

Để benchmark scale, chạy Locust headless và lưu CSV:

```powershell
docker compose -p k5-day14-observability run --rm locust `
  -f /mnt/locust/locustfile.py --host http://nginx --headless `
  -u 100 -r 10 -t 2m --csv /mnt/results/scale_1
docker compose -p k5-day14-observability up -d --scale agent=3
Start-Sleep -Seconds 15
docker compose -p k5-day14-observability run --rm locust `
  -f /mnt/locust/locustfile.py --host http://nginx --headless `
  -u 100 -r 10 -t 2m --csv /mnt/results/scale_3
```

Các thí nghiệm `MOCK_ERROR_RATE`, `MOCK_SLOW_RATE`, đổi model và pause một instance có thể làm thay đổi trạng thái service; chỉ chạy trên stack lab. Chụp dashboard/trace/alert và ghi thời gian alert thực tế. Dọn đúng project đã tạo:

```powershell
docker compose -p k5-day14-observability down
Set-Location ..\..\..
```

## Giới hạn và cách đọc kết quả

- `PASS` là hành vi đã được kiểm tra; `FAIL` là điều kiện đã chạy nhưng sai; `SKIP` là chưa cấu hình service/credential hoặc chưa bật bài test tùy chọn.
- CP6 yêu cầu tài khoản cloud và URL thật. Script không tự tạo tài khoản, deploy hay giả lập URL.
- CP7 full matrix, CP8 Locust/alert và screenshots là các thao tác riêng; không tự chạy mặc định để tránh tạo tải, tiêu quota hoặc dừng stack của bạn.
- Self-test rate limit có side effect; `--full-cp5` build/chạy Docker; chỉ chạy trong môi trường lab có thể kiểm soát.
- Chỉ ghi số liệu thu được tại lần chạy của bạn vào `BENCHMARK_REPORT.md`; không dùng ví dụ tài liệu làm kết quả.
