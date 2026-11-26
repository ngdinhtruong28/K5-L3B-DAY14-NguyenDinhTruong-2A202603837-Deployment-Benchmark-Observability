# Lab Day 14 — Câu trả lời nhiệm vụ

## Part 1: Localhost và Production

### Exercise 1.1: Các anti-pattern trong `develop/app.py`

1. `OPENAI_API_KEY` và `DATABASE_URL` được ghi cứng trong mã nguồn. Nếu chia sẻ hoặc commit tệp này, secret và thông tin xác thực có thể bị lộ.
2. `DEBUG = True` được cố định trong mã thay vì cấu hình theo môi trường đang chạy.
3. Ứng dụng dùng `print()` để ghi log và in cả API key, có thể làm lộ thông tin nhạy cảm trong log.
4. Không có endpoint `/health` để nền tảng kiểm tra tiến trình còn hoạt động hay không.
5. Server chỉ bind vào `localhost` và dùng cố định cổng `8000`; cấu hình này không phù hợp với lưu lượng từ bên ngoài/container hoặc biến `PORT` do cloud cung cấp.
6. `reload=True` luôn được bật; chế độ tự reload dành cho phát triển, không nên dùng trong production.
7. Không có xử lý vòng đời hoặc graceful shutdown rõ ràng.

### Exercise 1.2: Kiểm tra bản develop

- Request: `POST /ask?question=Hello`
- Kết quả: **HTTP 200**; mock LLM trả về câu trả lời.
- `GET /health` trên bản develop: **HTTP 404**.

### Exercise 1.3: So sánh develop và production

| Tính năng | Develop | Production | Tại sao quan trọng |
|---|---|---|---|
| Cấu hình | Giá trị và cổng được ghi cứng | `config.py` đọc các thiết lập như `HOST`, `PORT`, `DEBUG` và `ENVIRONMENT` từ biến môi trường | Có thể chạy cùng một image ở môi trường local, staging và production mà không sửa mã nguồn |
| Binding | `localhost:8000` | Mặc định dùng `0.0.0.0` và cổng đã cấu hình | Cho phép container, proxy và nền tảng cloud truy cập ứng dụng |
| Chế độ debug | Luôn bật | Được điều khiển bằng `DEBUG` | Tránh chạy hành vi dành cho phát triển ở production |
| Logging | Dùng `print()` và ghi cả key | Ghi log dạng JSON; sự kiện request/response không đưa key vào log | Log dễ tìm kiếm hơn và không làm lộ thông tin xác thực |
| Health/readiness | Không có health endpoint | Có `/health` và `/ready` | Phân biệt tiến trình còn sống với ứng dụng đã sẵn sàng nhận traffic |
| Shutdown | Không xử lý vòng đời rõ ràng | Uvicorn nhận SIGTERM và kích hoạt FastAPI lifespan; ứng dụng hạ readiness, chờ request đang chạy rồi dừng | Cho server cơ hội hoàn tất request đang chạy và giải phóng tài nguyên |
| Secret | Key và URL database ghi cứng | Cấu hình được đọc từ biến môi trường | Secret có thể được quản lý bên ngoài source control |

Ví dụ production không bắt buộc xác thực API key tại `/ask`; chỉ đưa key ra cấu hình môi trường không đồng nghĩa với việc đã có authentication.

### Bằng chứng kiểm thử

- Develop `POST /ask?question=Hello`: **HTTP 200**
- Develop `GET /health`: **HTTP 404**
- Production `GET /health`: **HTTP 200**
- Production `GET /ready`: **HTTP 200**
- Production `POST /ask` với JSON `{"question":"Hello"}`: **HTTP 200**

## Part 2: Docker

### Exercise 2.1: Dockerfile cơ bản

1. Base image: `python:3.11`.
2. Thư mục làm việc: `/app`.
3. `requirements.txt` được copy và cài dependencies trước khi copy mã ứng dụng. Docker có thể tái sử dụng layer dependencies khi chỉ mã nguồn thay đổi; dependencies chỉ cần cài lại khi requirements thay đổi.
4. `CMD` cung cấp lệnh/tham số mặc định và có thể dễ dàng bị ghi đè khi chạy container. `ENTRYPOINT` xác định chương trình thực thi; `CMD` có thể cung cấp tham số mặc định cho chương trình đó.

### Exercise 2.2–2.3: Build và so sánh image

Đã build từ thư mục gốc repo bằng các Dockerfile được cung cấp. Kích thước dưới đây lấy từ `docker image inspect` và quy đổi thống nhất sang MiB:

| Image | Kích thước |
|---|---:|
| Develop (single-stage, `python:3.11`) | 1,590.53 MiB |
| Production (multi-stage, `python:3.11-slim`) | 228.71 MiB |
| Mức giảm | 85.62% |

Builder stage cài dependencies và công cụ build; runtime stage bắt đầu từ image slim và chỉ copy dependencies cần để chạy cùng ứng dụng. Nhờ vậy, image cuối không chứa các công cụ build và có kích thước nhỏ hơn.

Image develop chạy thành công: `GET /health` và `POST /ask?question=Hello` đều trả về **HTTP 200**.

### Exercise 2.4: Compose stack

Compose stack gồm:

- **Nginx**: reverse proxy được publish ra host ở cổng 80/443; cấu hình Nginx hiện tại lắng nghe cổng 80 và chuyển tiếp request đến agent (không cấu hình TLS listener).
- **Agent**: dịch vụ FastAPI, được build từ Dockerfile production multi-stage.
- **Redis**: dịch vụ nội bộ dùng cho cache/session/rate limit.
- **Qdrant**: dịch vụ vector database nội bộ.

Agent chờ Redis và Qdrant vượt qua health check. Nginx chuyển tiếp traffic ứng dụng đến agent qua Docker network nội bộ.

- `GET http://localhost/health` qua Nginx: **HTTP 200**.
- `POST http://localhost/ask` với câu hỏi dạng JSON qua Nginx: **HTTP 200**.
- Compose khởi động thành công cả bốn dịch vụ. Có cảnh báo không gây lỗi rằng thuộc tính `version` cấp cao nhất trong tệp Compose đã lỗi thời.

## Part 3: Cloud Deployment (CP6)

- Cấu hình Railway nằm trong `06-lab-complete/railway.toml`; pipeline Cloud Run trong `cloudbuild.yaml` chạy test, build image, push image rồi deploy service. `service.yaml` khai báo scaling, tài nguyên, secrets và probes.
- Đã deploy lên Railway với Redis. URL public: `https://day14-lab14-production.up.railway.app`
- Biến môi trường đã đặt: `REDIS_URL` (reference variable), `AGENT_API_KEY`, `ENVIRONMENT=production`, `RATE_LIMIT_PER_MINUTE=10`, `DAILY_BUDGET_USD=1.0`.

```text
[CP6] Cloud deployment
  PASS: Railway and Cloud Run configuration files exist
  PASS: public GET /health — HTTP 200, expected 200
  PASS: public GET /ready — HTTP 200, expected 200
  PASS: public /ask without key returns 401 — HTTP 401, expected 401
  PASS: public /ask with key returns 200 — HTTP 200, expected 200

Summary: 5 PASS, 0 FAIL, 0 SKIP
```

## Part 4: API Security

### Exercise 4.1: API key

- Ứng dụng develop kiểm tra `X-API-Key` qua dependency trước khi xử lý `/ask`.
- Không có key: **HTTP 401 Unauthorized**. Key hợp lệ: **HTTP 200 OK**. Key sai: **HTTP 403 Forbidden** theo mã mẫu hiện tại.
- Rotate key bằng cách tạo key mới trong biến môi trường `AGENT_API_KEY`, cập nhật secret ở nơi chạy ứng dụng rồi khởi động/deploy lại; không ghi key vào source code.

### Exercise 4.2: JWT

- Đăng nhập bằng tài khoản demo `student` để nhận JWT; token được gửi trong header `Authorization: Bearer <token>` và hết hạn sau 60 phút.
- `/ask` không có token: **HTTP 401 Unauthorized**. Đăng nhập thành công: **HTTP 200**.
- Không ghi hoặc dán giá trị token vào bài nộp.

### Exercise 4.3–4.4: Rate limit và cost guard

- Mã mẫu dùng sliding-window counter: tài khoản user được 10 request/phút, admin 100 request/phút. Vượt giới hạn trả **HTTP 429** kèm `Retry-After`. Bản demo giữ counter trong RAM; hệ thống production cần Redis để chia sẻ state giữa các instance.
- Cost guard ước tính chi phí theo token, kiểm tra ngân sách trước khi gọi LLM, ghi nhận usage sau khi gọi; chặn ngân sách user bằng **HTTP 402** và có cảnh báo khi gần ngưỡng. Bản mẫu cũng có giới hạn tổng toàn cục; khi hết giới hạn toàn cục trả **HTTP 503**. Production nên lưu bộ đếm trong Redis hoặc database.

### Bằng chứng kiểm thử CP3

```text
API key thiếu:       HTTP 401
API key hợp lệ:      HTTP 200
JWT thiếu:           HTTP 401
Đăng nhập lấy JWT:   HTTP 200 (token đã lược bỏ)
10 request có JWT:   HTTP 200
Request thứ 11:      HTTP 429 Too Many Requests
```

## Part 5: Scaling & Reliability

### Health, readiness và graceful shutdown

- `/health` là liveness: báo process còn hoạt động. `/ready` là readiness: báo instance có nhận traffic được không; trong lúc startup/shutdown hoặc khi dependency cần thiết không sẵn sàng, không nên route traffic vào instance.
- CP4 develop trả **HTTP 200** ở `/health` và `/ready` khi sẵn sàng.
- Khi kiểm thử dừng container giữa một request `/ask`, request vẫn trả **HTTP 200**; container thoát với code **0 trong 3,13 giây**. Đã sửa xung đột do handler signal riêng chặn Uvicorn xử lý SIGTERM; để Uvicorn quản lý signal và kích hoạt lifespan shutdown.

### Stateless và load balancing

- Nginx phân phối request đến ba agent instance. Session/history được lưu trong Redis thay vì RAM riêng của từng instance, nên request tiếp theo có thể đến instance khác mà vẫn đọc được state.
- `test_stateless.py` đã chạy thành công: 5 request được phục vụ qua 3 instance; lịch sử hội thoại giữ đủ 10 message nhờ Redis.

## Part 6: Final Project — Production-ready agent

Đã hoàn thiện `06-lab-complete/`: cấu hình đọc từ environment, API key auth, health/readiness, rate limit và cost guard dùng Redis, JSON request logging, lifespan shutdown, Docker multi-stage chạy non-root với healthcheck, Compose agent + Redis, và Railway config.

### Kết quả kiểm tra đã quan sát

- Chạy checker đầy đủ trong Ubuntu WSL với Docker Desktop: image build thành công trong **35 giây**, kích thước **238 MB**; kiểm tra health, readiness, auth, Redis rate-limit state, cost guard, environment, JSON logs và graceful shutdown đều đạt.
- Kết quả mới nhất: **41/41 checks passed · PASS 12/12**. Kết quả cũ chạy trên Windows (11/12 do kiểm tra SIGTERM) đã được thay thế bằng lần chạy đầy đủ trong WSL.

```text
📋 Checklist Deliverable
   ✅ Dockerfile (multi-stage, < 500 MB)
   ✅ docker-compose.yml (agent + redis)
   ✅ .dockerignore
   ✅ Health check endpoint (GET /health)
   ✅ Readiness endpoint (GET /ready)
   ✅ API Key authentication
   ✅ Rate limiting
   ✅ Cost guard
   ✅ Config từ environment variables
   ✅ Structured logging
   ✅ Graceful shutdown
   ✅ Public URL ready (Railway / Render config)
Result: 12/12 tiêu chí đạt · 41/41 checks passed
🎉 PASS 12/12 — PRODUCTION READY!
```

## Part 7: Benchmark & Observability

### Metrics và quality gate

- Đã thêm Histogram `agent_question_length_chars`; đo độ dài câu hỏi trước khi xử lý, không tạo metric label có cardinality cao.
- Đã bổ sung tài liệu HPA và JWT vào knowledge base của agent v2. Eval trước sửa thiếu keyword ở `security-02` và `scaling-03`; sau sửa đạt **23/23 (100%)**, không có regression so với baseline v2.
- Đã thêm GitHub Actions workflow `.github/workflows/eval.yml`; CI khởi động v2 và yêu cầu accuracy 100%.

### Kết quả load test thực tế

Các lệnh chạy trong Linux container Python 3.11, 300 requests/mức concurrency, `MOCK_ERROR_RATE=0`; SLO của load test là p95 ≤ 500 ms và error rate ≤ 2%.

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---:|---:|---:|---:|---:|---:|---|
| 1 | 4.28 | 188.2 | 217.4 | 1696.2 | 0% | PASS |
| 10 | 39.29 | 192.1 | 221.8 | 1694.5 | 0% | PASS |
| 50 | 102.31 | 202.8 | 297.4 | 1727.2 | 0% | PASS |
| 100 | 45.74 | 657.9 | 4370.0 | 4916.5 | 0% | FAIL — p95 vượt SLO |

| `MOCK_SLOW_RATE` | Avg (ms) | p95 (ms) | p99 (ms) | Error rate |
|---:|---:|---:|---:|---:|
| 0 | 191.3 | 219.1 | 235.0 | 0% |
| 0.03 | 209.5 | 221.3 | 1658.7 | 0% |
| 0.1 | 353.5 | 1691.3 | 1709.4 | 0% |

### Kết quả eval

| Phiên bản | Accuracy | Số câu đúng | Avg tokens/câu | Tổng cost | Cost/câu đúng |
|---|---:|---:|---:|---:|---:|
| v1 | 4.3% | 1/23 | 57.6 | $0.000411 | $0.00041055 |
| v2 | 100% | 23/23 | 113.7 | $0.000790 | $0.00003436 |
| v2 sau khi sửa KB | 100% | 23/23 | 113.7 | $0.000790 | $0.00003436 |

RPS không tăng tuyến tính vô hạn: ở concurrency 100, latency và p95 tăng mạnh, throughput giảm so với concurrency 50. p99 phản ứng rõ với một phần request chậm; average có thể che giấu tail latency.

### CP8: Production Observability (tiếp Part 7)

- Đã build và chạy stack Docker Compose gồm agent, Nginx, Prometheus, Grafana, Jaeger và Locust. Sửa Dockerfile để user `agent` dùng đúng Python user-site directory; trước sửa container khởi động nhưng restart do không import được `uvicorn`.
- Đã cập nhật CP8 self-test kiểm tra trang Jaeger UI ở `/` (Jaeger 2.23 trả 404 ở endpoint cũ `/api/services`). `python -X utf8 self_test_lab14.py --only CP8 --run-cp8-alert-tests` cho kết quả **11 PASS, 0 FAIL, 0 SKIP**.
- Promtool alert tests thành công: error rate 10% kích hoạt `AgentHighErrorRate`; 1% không kích hoạt; instance mất kết nối kích hoạt `AgentInstanceDown`.
- Grafana provisioned dashboard tải được. Ảnh dashboard hiện lưu cho thấy 1 agent instance up tại thời điểm chụp; các kết quả Locust riêng có thử nghiệm scale 1 và 3 replicas. Sau Locust load, Jaeger UI tìm được 20 trace của `observable-agent`.
- Ảnh Prometheus hiện lưu chỉ thấy **1 alert đang firing** (`AgentInstanceDown`), chưa đáp ứng yêu cầu ảnh có ít nhất 2 alert firing. Cần chạy chaos test và chụp lại sau khi hai alert chuyển sang `FIRING`.

### Locust smoke test (5 users, 30 giây mỗi lần)

| Agent replicas | /ask requests | Tổng requests | Failures | Avg latency | p95 | p99 | Requests/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 90 | 95 | 0 | 276.6 ms | 1700 ms | 2300 ms | 3.26 |
| 3 | 84 | 97 | 0 | 198.4 ms | 230 ms | 1700 ms | 3.38 |

Đây là smoke test ngắn với ít user, không đủ để kết luận throughput scaling tuyến tính; kết quả chủ yếu xác nhận stack vẫn phục vụ được khi scale từ 1 lên 3 replicas.

### Ghi chú về môi trường và kiểm chứng

Checker CP5 đầy đủ được chạy trong Ubuntu WSL với Docker Desktop integration. Các endpoint CP1 được chạy thử trong Linux container dùng Python 3.11; dùng host port 18001/18002 vì cổng 8000 trên host đã được sử dụng. Các phép thử CP1/CP2 không cần sửa source của hai phần đó. Image và Compose service của CP2 được build/chạy bằng Docker context theo hướng dẫn.

## Nhật ký sử dụng AI

- Dùng AI để đọc hướng dẫn lab, xác định nội dung CP1/CP2, soạn câu trả lời và chạy các lệnh kiểm chứng.
- Đã kiểm chứng trong workspace: CP1–CP5 và CP7–CP8; build/kích thước image Docker; API key/JWT/rate limit; health/readiness; stateless session qua Redis; graceful shutdown; eval/load test, dashboard, traces và Prometheus alert rules.
- Hãy xem lại và cá nhân hóa phần giải thích trước khi nộp.
