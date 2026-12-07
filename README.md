# CoinsProphet

> Real-time AI-powered cryptocurrency market analysis using
> Retrieval-Augmented Generation (RAG) over live market data.

![Python](https://img.shields.io/badge/Python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-latest-green)
![Docker](https://img.shields.io/badge/Docker-Compose-blue)
![pgvector](https://img.shields.io/badge/pgvector-HNSW-orange)
![OpenAI](https://img.shields.io/badge/OpenAI-GPT--5.4--mini-purple)
![License](https://img.shields.io/badge/License-MIT-yellow)

## Overview

This platform collects real-time cryptocurrency prices and news, generates semantic vector embeddings, and answers natural language questions about the crypto market using a RAG pipeline.

**Example:**

Question : "What is happening with Bitcoin this week?"

Answer   : "Bitcoin is rebounding this week, holding above $74,000 after breaking the $73,000 resistance. The move is driven by strong ETF inflows and improving risk sentiment..."  
Sources  : CoinDesk (Apr 15), CoinTelegraph (Apr 14)

## Architecture

```mermaid
graph LR
    CG[CoinGecko API] -->|prices every 5min| PC[price_collector]
    RSS[RSS Feeds] -->|news every 15min| NC[news_collector]
    CMC[CoinMarketCap scraper] -. fallback .-> PC

    PC -->|rpush| RD[(Redis)]
    NC -->|rpush| RD

    RD -->|blpop| W[Worker]
    W -->|upsert prices| PG[(PostgreSQL + pgvector)]
    W -->|embed + insert news| PG

    PG --> FA[FastAPI :8000]
    OAI[OpenAI API] <-->|embed + generate| FA
    RG[report_generator] -->|daily 08:00 UTC| FA

    FA -->|prices / news / ask / reports| FE[React Frontend :3002]
    PG --> GF[Grafana :3000]
```

## Tech Stack

| Layer | Technology |
|---|---|
| Price data | CoinGecko API |
| News data | RSS feeds (CoinDesk, CoinTelegraph, Decrypt) |
| Fallback scraper | Playwright + BeautifulSoup |
| Message queue | Redis |
| Database | PostgreSQL + pgvector |
| Embeddings | OpenAI text-embedding-3-small (1536 dims) |
| Vector index | pgvector HNSW (cosine similarity) |
| LLM | OpenAI GPT-5.4-mini |
| API | FastAPI |
| Frontend | React 18 + Recharts |
| Monitoring | Grafana |
| Infrastructure | Docker Compose — 10 services |
| CI/CD | GitLab CI: ruff, pytest, per-service Docker builds with layer cache, deploy runner on the VM, smoke test |

## Project Structure

```
CoinsProphet/
├── api/
│   ├── main.py              # FastAPI endpoints (/prices, /news, /ask, /reports…)
│   ├── rag.py               # RAG pipeline (embed, pgvector search, GPT-5.4-mini)
│   ├── db.py                # Shared PostgreSQL connection helper
│   └── Dockerfile
├── collectors/
│   ├── price_collector.py   # CoinGecko API — every 5 minutes
│   ├── news_collector.py    # RSS feeds — every 15 minutes
│   ├── Dockerfile
│   └── scrapers/
│       ├── app.py           # Fallback scraper microservice (Playwright)
│       ├── coinmarketcap.py
│       └── Dockerfile
├── worker/
│   ├── worker.py            # Redis queue processor (blpop)
│   ├── embedding.py         # OpenAI embedding generation
│   └── Dockerfile
├── report_generator/
│   ├── report_generator.py  # Daily market report via POST /reports/generate
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── App.js           # 3-column layout (sidebar / chart+chat / movers+news)
│   │   ├── App.css          # Binance-style design system + responsive breakpoints
│   │   ├── components/
│   │   │   ├── PriceCards.jsx
│   │   │   ├── PriceChart.jsx
│   │   │   ├── TopMovers.jsx
│   │   │   ├── NewsPanel.jsx
│   │   │   ├── ChatRAG.jsx
│   │   │   ├── ReportsPanel.jsx
│   │   │   └── StatsBar.jsx
│   │   └── services/api.js  # API client
│   ├── Dockerfile.dev       # Dev image (copies node_modules from host)
│   └── package.json
├── bdd/
│   ├── schema.sql           # PostgreSQL + pgvector schema (new databases)
│   └── migrations/          # Idempotent SQL applied on every deploy
├── grafana/                 # Dashboard configuration
├── nginx/
│   └── nginx.conf           # Reverse proxy + HTTPS (production)
├── docker-compose.yml       # 10 services orchestration (dev)
├── docker-compose.prod.yml  # Production stack (registry images + nginx)
├── .gitlab-ci.yml           # CI/CD: lint, tests, image builds, deploy, smoke test
├── pyproject.toml           # Ruff (lint) configuration
├── requirements-test.txt    # Test-only dependencies (pytest, httpx)
└── .env.exemple             # Environment variables template
```

## Services

| Service | Role | Port |
|---|---|---|
| postgres | PostgreSQL + pgvector | 5432 |
| redis | Message queue | 6379 |
| worker | Queue processor + embeddings | — |
| price_collector | CoinGecko price fetcher | — |
| news_collector | RSS news fetcher | — |
| scraper | CoinMarketCap fallback | 8001 |
| api | FastAPI RAG endpoint | 8000 |
| report_generator | Daily market report generator | — |
| grafana | Monitoring dashboard | 3000 |
| frontend | React dashboard | 3002 |

## Quick Start

### Prerequisites

- Docker Desktop
- OpenAI API key — [platform.openai.com](https://platform.openai.com)
- CoinGecko API key — [coingecko.com/developers](https://www.coingecko.com/en/developers/dashboard)

### Installation

```bash
git clone https://github.com/DavRengifo/CoinsProphet.git
cd CoinsProphet

# Configure environment variables
cp .env.exemple .env
# Edit .env with your API keys

# Install frontend dependencies locally (required for Dockerfile.dev)
cd frontend && npm install && cd ..

# Build and start all services
docker compose up --build -d

# Check all services are running
docker ps
```

### Verify the data pipeline

```bash
docker exec -it postgres_container psql -U your_user -d crypto_rag \
  -c "SELECT COUNT(*) FROM tokens;
      SELECT COUNT(*) FROM price_snapshots;
      SELECT COUNT(*) FROM news;
      SELECT COUNT(*) FROM embeddings_news;"
```

## Tests

Each Python service is tested from its own folder, with its own dependencies:

```bash
cd api        && pip install -r requirements.txt -r ../requirements-test.txt && python -m pytest
cd worker     && pip install -r requirements.txt -r ../requirements-test.txt && python -m pytest
cd collectors && pip install -r requirements.txt -r ../requirements-test.txt && python -m pytest

ruff check .   # lint, from the repository root (configuration in pyproject.toml)
```

Postgres, Redis and OpenAI are replaced by in-memory fakes: no running service and no API key are needed.
The worker tests include a regression test for duplicated embeddings (see `bdd/migrations/001_unique_news_embedding.sql`).

## Production Deployment

Production runs on a single **GCP e2-micro VM** (us-east1, Ubuntu 24.04 LTS, 1 GB RAM + 2 GB swap, 30 GB standard persistent disk) with `docker-compose.prod.yml`, behind nginx with a Let's Encrypt certificate.

### How it is wired

| Piece | Where it lives | Notes |
|---|---|---|
| Application stack | `docker-compose.prod.yml` | postgres, redis, worker, scraper, api, report_generator, frontend, nginx. Images are pulled from the GitLab registry (`registry.gitlab.com/argau13/coinsprophet/*`) |
| Collectors | `deploy/crontab` | **Not** long-running services: cron starts `price_collector` (every 5 min) and `news_collector` (every 15 min) with `RUN_ONCE=1`, so each container runs one cycle and exits. This keeps RAM free on the e2-micro. `flock` prevents overlapping runs |
| Secrets | `/home/argau13/coinsprophet/.env` on the VM | Never committed (see `.env.exemple`). Used by Compose (`env_file`) and by the cron jobs (`--env-file`) |
| TLS | `/etc/letsencrypt` on the VM | Issued by certbot in standalone mode, mounted read-only into nginx |
| Database volume | Docker volume `crypto-rag-project_postgres_data` | Declared `external: true`, so it must exist before the first `up` |

Only nginx publishes ports (80/443). Postgres, Redis, the API and the scraper are reachable only on the internal Compose network `coinsprophet_crypto_network`.

### Rebuilding the server from scratch

```bash
# 1. VM: e2-micro, Ubuntu 24.04 LTS x86/64, standard disk, HTTP/HTTPS allowed.
#    Swap (2 GB) and Docker can be installed by a startup script.
sudo usermod -aG docker $USER   # then reconnect

# 2. Configuration only (no need for frontend/node_modules on the server)
git clone --depth 1 --filter=blob:none --sparse https://github.com/DavRengifo/CoinsProphet.git ~/coinsprophet
cd ~/coinsprophet && git sparse-checkout set nginx bdd deploy
cp .env.exemple .env && chmod 600 .env   # then fill in the values (DEBUG=false)

# 3. Database volume and TLS certificate (DNS must already point to the VM)
docker volume create crypto-rag-project_postgres_data
sudo apt-get install -y certbot
sudo certbot certonly --standalone -d coinsprophet.davrengifo.dev \
  --pre-hook "docker stop crypto_nginx || true" --post-hook "docker start crypto_nginx || true"

# 4. Start the stack and the collectors
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
crontab deploy/crontab

# 5. GitLab runner for the deploy job (shell executor, jobs run as argau13)
curl -L "https://packages.gitlab.com/install/repositories/runner/gitlab-runner/script.deb.sh" | sudo bash
sudo apt-get install -y gitlab-runner
mv ~/.bash_logout ~/.bash_logout.bak   # Ubuntu's clear_console there breaks the shell executor
sudo gitlab-runner uninstall
sudo gitlab-runner install --user=argau13 --working-directory=/home/argau13
sudo gitlab-runner start
sudo gitlab-runner register --non-interactive --url https://gitlab.com \
  --token <glrt-token> --executor shell --description gcp-vm-runner
```

The runner token comes from GitLab (Settings > CI/CD > Runners > New project runner) with the tag `gcp-vm`, "Run untagged jobs" unchecked and "Protected" checked, so that it only runs the deploy job of `main`.

The certbot hooks stop nginx for a few seconds during automatic renewals, since certbot needs port 80.

### CI/CD pipeline

`.gitlab-ci.yml` runs on every push to `main` (push to GitHub first: the VM checkout pulls from GitHub):

| Stage | Where | What |
|---|---|---|
| test | GitLab shared runners | `ruff check` and the pytest suites of `api`, `worker` and `collectors` (JUnit reports in the pipeline "Tests" tab) |
| build | GitLab shared runners | One job per image, only when that image's files changed. Images are tagged with the commit SHA and `latest`; the previous `latest` is used as layer cache (`BUILDKIT_INLINE_CACHE=1`) |
| deploy | The VM, runner tagged `gcp-vm` | `git reset` of `~/coinsprophet` to the pipeline commit, `compose pull`, SQL migrations, `compose up -d`, new collectors image, crontab from `deploy/crontab`. Recorded as the `production` environment in GitLab |
| verify | GitLab shared runners | The public site must answer on `/api/health`, `/api/stats` and `/` within 2 minutes |

A change to the README alone starts no job. "Build > Pipelines > Run pipeline" in GitLab runs every job (full rebuild and deploy), and `[skip ci]` in a commit message skips the pipeline.

### Database migrations

`bdd/schema.sql` only runs when the database volume is created. Later schema changes go in `bdd/migrations/NNN_description.sql`: the deploy job applies every file in order on each deploy, so each file must be idempotent (`IF NOT EXISTS`, deletes that become no-ops, and so on).

### Updating by hand

Without the pipeline (for example if the runner is down):

```bash
cd ~/coinsprophet && git pull
docker compose -f docker-compose.prod.yml pull && docker compose -f docker-compose.prod.yml up -d
docker exec crypto_nginx nginx -s reload
```

### Lessons learned

The VM was lost in December 2026 when the GCP free-trial billing account was closed: the instance, its disk, its IP address and the database backup stored on that same disk were deleted. Everything needed to rebuild it is now in this repository (`docker-compose.prod.yml`, `deploy/crontab`, this section); only the `.env` values and the database content live outside it.

## API Reference

### `POST /ask`

Ask a natural language question about the crypto market.

**Request**
```json
{
  "question": "Why is Ethereum dropping today?"
}
```

**Response**
```json
{
  "answer": "Ethereum is down today due to...",
  "sources": [
    {
      "title": "ETH drops amid market uncertainty",
      "source": "CoinDesk",
      "published_at": "2026-04-15T10:00:00Z",
      "distance": 0.4415
    }
  ]
}
```

### `GET /prices`

Returns real-time prices for all tracked tokens (BTC, ETH, SOL, BNB, ADA, XRP, DOGE, DOT).

### `GET /prices/{symbol}/history`

Returns price history for a token (24h / 7d periods, cached 5 min).

### `GET /prices/top-movers`

Returns tokens with the largest 24h price change.

### `GET /stats`

Returns aggregate platform stats (e.g. total tokens tracked, news articles collected).

### `GET /news?symbol=BTC`

Returns latest news articles. Filters by token if `symbol` is provided, falls back to general market news.

### `GET /reports/market/latest`

Returns the latest auto-generated daily market report (Markdown), cached in Redis for 1 hour.

### `POST /reports/generate`

Generates a custom report for a given list of symbols.

```json
{ "symbols": ["BTC", "ETH", "SOL"] }
```

### `GET /health`

```json
{"status": "ok"}
```

### Interactive API docs

http://localhost:8000/docs

## Database Schema

```sql
tokens          -- tracked cryptocurrencies (BTC, ETH, SOL...)
price_snapshots -- price history with market_cap, volume, change_24h
news            -- collected articles with source and published_at
embeddings_news -- vector embeddings (1536 dims, HNSW cosine index)
reports         -- generated market reports (daily + custom), with symbols[]
```

## Roadmap

- [x] Real-time price collection (CoinGecko API)
- [x] News collection (RSS feeds)
- [x] Vector embeddings (OpenAI text-embedding-3-small)
- [x] RAG pipeline (pgvector HNSW + GPT-5.4-mini)
- [x] REST API (FastAPI)
- [x] React frontend — price charts, top movers, news, chat, reports
- [x] Daily market report generator
- [x] CI/CD (GitLab CI: lint, unit tests, per-service image builds, deploy, smoke test)
- [x] Cloud deployment (GCP VM + nginx reverse proxy + HTTPS)
- [ ] Sentiment analysis
- [ ] User authentication + subscriptions (V2)
- [ ] Price trend predictions (V3)

## License

MIT
