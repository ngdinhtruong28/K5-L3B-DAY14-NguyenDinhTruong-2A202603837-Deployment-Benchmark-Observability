# Deployment Information

## Public URL
https://day14-lab14-production.up.railway.app

## Platform
Railway

## Test Commands

### Health Check
```bash
curl https://day14-lab14-production.up.railway.app/health
# Expected: {"status": "ok"}
```

### Readiness Check
```bash
curl https://day14-lab14-production.up.railway.app/ready
# Expected: {"ready": true} (HTTP 200 when Redis is connected)
```

### API Test — without key (expects 401)
```bash
curl -X POST https://day14-lab14-production.up.railway.app/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Hello"}'
# Expected: HTTP 401 Unauthorized
```

### API Test — with authentication (expects 200)
```bash
curl -X POST https://day14-lab14-production.up.railway.app/ask \
  -H "X-API-Key: YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"question": "What is deployment?"}'
# Expected: HTTP 200 with JSON response
```

## Environment Variables Set
- `PORT` (Railway default)
- `REDIS_URL` (Railway Redis reference variable)
- `AGENT_API_KEY` (secret, not shown)
- `ENVIRONMENT` = production
- `RATE_LIMIT_PER_MINUTE` = 10
- `DAILY_BUDGET_USD` = 1.0

## Self-Test Results

```text
[CP6] Cloud deployment
  PASS: Railway and Cloud Run configuration files exist
  PASS: public GET /health — HTTP 200, expected 200
  PASS: public GET /ready — HTTP 200, expected 200
  PASS: public /ask without key returns 401 — HTTP 401, expected 401
  PASS: public /ask with key returns 200 — HTTP 200, expected 200

Summary: 5 PASS, 0 FAIL, 0 SKIP
```

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
