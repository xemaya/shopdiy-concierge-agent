# shopdiy-concierge agent

Thin Python proxy agent. Receives v2 chatbox envelopes, forwards the
relevant fields to `findu-concierge` over HTTP, converts the synchronous
JSON reply back into a v2 SSE stream.

```
chatbox (concierge shop iframe)
  │  v2 envelope POST
  ▼
this agent (worker pool, FastAPI)
  │  POST /api/v1/concierge/turn  (JSON)
  ▼
findu-concierge  (Java service: routing + session + Lark adapter)
```

All routing intelligence lives in `findu-concierge`. This agent is
deliberately dumb so the routing logic can't drift.

## Local dev

```bash
pip install fastapi uvicorn httpx a2h-agent
CONCIERGE_BASE_URL=http://localhost:8820/findu-concierge \
    uvicorn server:app --reload --port 8080
```

Smoke:

```bash
curl -N -X POST localhost:8080/chat \
     -H 'Content-Type: application/json' \
     -d '{
       "apiVersion":"a2h/v2",
       "session_id":"sess-1",
       "shop_id":99,
       "buyer":{"id":"web-vis-1","nickname":"测试","guest":true},
       "history":[],
       "message":{"text":"我想算个塔罗"}
     }'
```

## Deploy via standard agent-package flow

1. Push this directory to a git repo (e.g. `xemaya/shopdiy-concierge-agent`)
2. In shopdiy operator account, **shop owner = the platform user** for the
   concierge shop (Task 10 covers shop creation), submit the package:
   ```bash
   a2h shop agent submit \
       --shop-id <CONCIERGE_SHOP_ID> \
       --version 0.1.0 \
       --git https://github.com/xemaya/shopdiy-concierge-agent \
       --ref main
   ```
3. Wait for build (`a2h shop agent list --shop-id ...` → status=ready)
4. Activate:
   ```bash
   a2h shop agent activate --shop-id <CONCIERGE_SHOP_ID> --package-id <id>
   ```

The worker task definition needs `CONCIERGE_BASE_URL` set so the agent
can reach `findu-concierge`. Today this is a per-deployment manual step
(operator edits the task definition's environment after activation, then
forces a new deployment); a follow-up will let the activator pull this
from agent.yaml `env`.

## Env

| name | required | example |
|---|---|---|
| `CONCIERGE_BASE_URL` | yes | `http://findu-concierge.findu.internal:8820/findu-concierge` |
| `CONCIERGE_TIMEOUT_SECONDS` | no | `60` |
| `A2H_TOKEN` | yes (platform-injected) | unused |
