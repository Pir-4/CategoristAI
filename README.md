# CategoristAI — Financial Transaction Intelligence: Master Blueprint

## 1. Project Vision
A self-learning personal finance system designed to automate expense categorization using **RAG (Retrieval-Augmented Generation)** and **AI Agents**. Handles multi-currency accounts, internal transfers, and researches unknown merchants via tiered search tools.

---

## 2. Technology Stack
*   **Package Manager:** **uv** (Astral's high-performance Python bundler).
*   **Backend:** FastAPI (Python 3.14+, Asynchronous).
*   **Frontend:** Vite + React + TypeScript SPA with Mantine, React Router and TanStack Query (pnpm, Biome); its API client is generated from the backend's OpenAPI.
*   **Primary DB:** PostgreSQL (Storage on External HDD).
*   **Vector DB:** Qdrant (Storage on External HDD).
*   **AI Engine:** Pydantic AI (Agentic logic & Structured output).
*   **LLM & Embeddings:** Google Gemini 1.5 Flash (LLM), Gemini Embedding API.
*   **Search Tools:** Perplexity API (Tier 1), DuckDuckGo Search (Tier 2 Fallback).
*   **Deployment:** Docker Compose on Raspberry Pi (ARM64).
*   **Networking:** Tailscale (Secure Mesh VPN).

---

## 3. Domain Model
The domain language (Account, Transaction, Balance, Category, Upload Batch, …) is defined in
[`GLOSSARY.md`](GLOSSARY.md); the decisions behind it are in [`docs/adr/`](docs/adr/).
The SQLAlchemy models in `backend/app/models/` are the source of truth for the schema.

---

## 4. AI & RAG Logic Flow
1.  **Ingestion:** Parse CSV -> PostgreSQL.
2.  **RAG Search:** Create embedding -> Query Qdrant for Top-3 matches.
3.  **Agent Reasoning (Pydantic AI):**
    *   Check for Internal Transfers.
    *   Research unknown merchants via **Perplexity/DuckDuckGo tool**.
    *   Categorize and return structured JSON.
4.  **Feedback Loop:** User approval -> Vectorize & Sync to Qdrant (Outbox Pattern).

---

## 5. Infrastructure & Security (Raspberry Pi)
*   **Dependency Management:** `uv` will be used to manage `backend/pyproject.toml` and generate lightning-fast Docker builds.
*   **Storage:** External HDD for PostgreSQL and Qdrant data volumes.
*   **Security:** Tailscale VPN (no open ports), SSH keys only, `Fail2Ban`, `Unattended-Upgrades`.

---

## 6. Implementation Roadmap

The plan puts **manual use first**: get a working tool on the Raspberry Pi that can
replace (or run alongside) the Google Sheet the finances are kept in today, then
bring in AI step by step on top of a system that is already in daily use.

*   **Phase 1: Local Foundation.** FastAPI skeleton, Auth, SQLAlchemy models, migrations (done).
*   **Phase 2: Ingestion & Categories.** CSV parsing, deduplication, derived balances
    and reconciliation (done), plus manual categorisation: create and edit Categories,
    assign one to a Transaction, assign one to many Transactions at once.
    *Open question, to design before building:* splitting one transaction across
    several Categories — e.g. a transfer that reimburses a family member for purchases
    made on their own card — without counting the money twice.
*   **Phase 3: Web UI.** Login, account balances, manual categorisation, and spending
    statistics by Category (per currency; amounts in different currencies are never
    added together).
*   **Phase 4: Deploy to Raspberry Pi.** OS, Tailscale, external HDD, Docker Compose
    with `uv`-based builds, and the end-to-end smoke test. Real day-to-day use starts here.
*   **Phase 5: AI Categorisation.** Pydantic AI agent + Perplexity/DuckDuckGo research
    tools, rolled out gradually onto the running deployment.
*   **Phase 6: Memory & RAG.** Qdrant integration and the Outbox Sync Pattern.

**Later (unscheduled):** currency conversion (GBP/EUR) and cross-currency totals,
Telegram bot, merchant → category rules, category hierarchy.
