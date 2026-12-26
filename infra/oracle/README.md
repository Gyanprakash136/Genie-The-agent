# Twiggy Genie — Oracle Cloud Always Free Deployment

> Fallback option: [render.yaml](../../render.yaml) remains preserved if `VM.Standard.A1.Flex` capacity is unavailable in your OCI home region.

## 1. Architecture & Eligibility

- **OCI VM (`VM.Standard.A1.Flex` ARM64):** Ubuntu 24.04/22.04 LTS ARM64, up to 2 OCPUs / 12 GB RAM / 50 GB boot volume (verify your tenancy's Always Free allowance in OCI Console → Governance & Administration → Tenancy Details / Limits before provisioning; do not upgrade or provision paid shapes).
- **Services on VM:** `caddy` (ports `80`/`443` only, automatic Let's Encrypt HTTPS, non-buffered SSE/MCP), `backend` (FastAPI + `/mcp` + `OrderSimulatorWorker` + `OutboxWorker` on private `twiggy_internal` network), `redis` (`redis:7-alpine` with AOF persistence on private `twiggy_internal` network).
- **Managed External Services:** Supabase PostgreSQL (already at migration `0016_user_unverified_allergens`), Supabase Auth, Gemini 2.5 Flash (`LLM_PROVIDER=gemini`), and Vercel (`apps/frontend`).

### Idle-Instance Reclamation Risk
Per Oracle Always Free documentation, OCI may reclaim an Always Free `VM.Standard.A1.Flex` instance if **CPU, memory, and network** 95th-percentile utilization all remain **below 20%** continuously over a **7-day period**. Do not generate artificial load to circumvent provider policies; retain Supabase PostgreSQL as the source of truth and keep `infra/oracle/` reproducible for rapid rebuilds.

## 2. Network & Firewall Security

1. **OCI VCN Security List / NSG Ingress Rules:**
   - `TCP 80` from `0.0.0.0/0` (HTTP → HTTPS redirect & ACME HTTP-01)
   - `TCP 443` from `0.0.0.0/0` (HTTPS API + `/mcp` + SSE)
   - `TCP 22` restricted to your admin IP CIDR (`<YOUR_IP>/32`), SSH key-only (`PasswordAuthentication no`)
   - Do **not** open `8000` (backend), `6379` (Redis), or `5432` (PostgreSQL).
2. **Ubuntu OS Firewall (`iptables` / `netfilter-persistent` on OCI Ubuntu images):**
   OCI Ubuntu images ship with restrictive `iptables` rules. Allow `80` and `443` before deploying:
   ```bash
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```

## 3. Initial VM Setup & Deployment

1. **Install Docker & Compose plugin on Ubuntu ARM64:**
   ```bash
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker "$USER"
   newgrp docker
   ```
2. **Clone repository & configure `.env.oracle`:**
   ```bash
   git clone https://github.com/Gyanprakash136/Genie-The-agent.git
   cd Genie-The-agent/infra/oracle
   cp .env.oracle.example .env.oracle
   chmod 600 .env.oracle
   # Edit .env.oracle with API_DOMAIN (e.g. <public-ip>.sslip.io or custom DNS),
   # Supabase DATABASE_URL / MIGRATION_DATABASE_URL, SUPABASE_URL,
   # SUPABASE_PUBLISHABLE_KEY, CORS_ORIGINS, and GEMINI_API_KEY.
   ```
3. **Verify Supabase migration state (do NOT destructively reseed or reset):**
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.oracle run --rm backend alembic current
   ```
4. **Deploy:**
   ```bash
   ./deploy.sh
   ```

## 4. Operations, Logs, Rollback & Recovery

- **SSH Access:** `ssh -i ~/.ssh/<oci-key> ubuntu@<OCI_PUBLIC_IP>`
- **Health Checks:**
  ```bash
  curl -sf https://<API_DOMAIN>/health/live
  curl -sf https://<API_DOMAIN>/health/ready
  ```
- **Log Inspection:**
  ```bash
  docker compose -f docker-compose.prod.yml logs -f --tail=100 backend caddy redis
  ```
- **Restart / Rollback:**
  ```bash
  docker compose -f docker-compose.prod.yml restart backend
  # Rollback to a prior commit:
  git checkout <previous-commit-sha> && cd infra/oracle && ./deploy.sh
  ```
- **Redis & VM Restart Behavior:** All services use `restart: unless-stopped`; `redis` uses AOF (`--appendonly yes`) on `redis_data`. If `redis` fails or is cleared, `backend` continues in degraded mode using PostgreSQL as the source of truth.
- **Database & Repo Recovery:** All persistent commerce state (users, profiles, catalogue, carts, orders, confirmations) lives in managed Supabase PostgreSQL; re-running `git clone` + `./deploy.sh` on a fresh VM restores full service without data loss.
