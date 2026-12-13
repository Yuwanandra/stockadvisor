# StockAdvisor

A local-first portfolio assessor: import your holdings, see explained visualizations, get per-holding recommendations from a
local LLM grounded in news, social and GitHub evidence (RAG), and export everything as a PDF. You can fine-tune the model
on your own feedback with QLoRA.

Not financial advice. It summarises evidence and risk; it does not predict prices.

## Run it

```bash
# 1. backend (Python 3.10+)
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-local.txt
uvicorn app.main:app --port 8000

# 2. frontend (Node 20+)
cd frontend
npm install
npm run dev                                           # http://localhost:3000

# 3. local AI (optional, the app works without it using a transparent rules engine)
ollama pull qwen2.5:3b-instruct
set SA_OLLAMA_MODEL=qwen2.5:3b-instruct               # Linux/macOS: export SA_OLLAMA_MODEL=...
```

Click **Try sample** in the sidebar to explore before importing real data.
Offline or no internet: `SA_DEMO=always` runs entirely on clearly-labelled synthetic prices.

## What is in it

| Area | How it works |
|---|---|
| Portfolio input | CSV/Excel upload (Stockbit, IPOT, Indo Premier, Ajaib, Bibit presets, lot to share conversion) or manual form |
| Markets | IDX (`BBCA.JK`), US/ETFs, global suffixes (`.T`, `.HK`, `.SI`, ...), crypto (`BTC-USD`) via yfinance; all converted to your base currency (default IDR) |
| Filters | Country, currency, asset type, sector, risk level, time range; every chart and the advice respect them |
| Visualizations (14) | Growth vs benchmark, drawdown, allocation (5 lenses), holdings map, monthly heatmap, correlation, risk vs money share, efficient-frontier cloud, stress tests, money flow (money in and out, CMF trend, per-holding, MFI vs momentum), sentiment by source, technical scorecard |
| Explanations | Each chart's headline is a plain-English conclusion computed from your numbers (for example "Your mix beat IHSG by 50.1%"), with a margin note beside it: What you see / How to read it / Why it matters. The same text goes into the PDF |
| Design | A two-ink print look (ultramarine and orange-red on paper, teal for gains), one scrolling story in six chapters, light and dark themes, fonts bundled locally so it works offline |
| Evidence | RSS (Indonesian and global media), Reddit public JSON, GitHub repo search and any raw CSV URLs you list in `SA_GITHUB_DATASETS`. Each document carries a trust tier: official, media, social, github |
| RAG | ChromaDB + MiniLM if installed, otherwise TF-IDF. Ticker-aware retrieval, numbered citations in the output |
| Advisor | Numbers are computed in code; the LLM only interprets them and writes the reasoning as JSON (Buy more / Hold / Trim / Sell, target weight, risks, sources). Falls back to rules if Ollama is down, and each card says which engine produced it |
| PDF | `Download PDF report` in the Advisor tab |

Add official sources (IDX/OJK filings, SEC EDGAR) by adding feeds to `RSS_FEEDS` in `backend/app/config.py` with tier `official`.

## Train your own LoRA (RTX 4060 8 GB)

```bash
cd training
pip install -r requirements.txt            # needs the CUDA build of PyTorch already installed; the pins keep it
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # must still say +cu121 and True
python build_dataset.py --bootstrap 200    # uses your feedback (thumbs / edited action) + rule-engine teacher examples
python train_lora.py                       # QLoRA on Qwen2.5-3B, ~5-6.5 GB VRAM
python export_to_ollama.py                 # creates the Ollama model "stockadvisor"
python eval_adapter.py --models qwen2.5:3b-instruct stockadvisor
set SA_OLLAMA_MODEL=stockadvisor
```

Be realistic about what this does. LoRA teaches the model your preferences, your risk discipline, the output format and how
to weigh evidence. It does not teach it to beat the market. The more you press 👍 / 👎 or change the action in the Advisor tab,
the better the dataset. Bootstrapped examples teach format only, so keep real feedback as the majority over time.
8 GB fits a 3B model for training. A 7B model will not fit; train 3B or rent a GPU.

## Tests

`cd backend && python -m pytest` (offline, synthetic data).

## Put it on the web (free)

This puts a public demo online using only free plans: the website and the Python API on Vercel, and a small Postgres database on Neon. Anyone can open it and upload their own holdings. Each visitor only sees their own, and it is deleted after 24 hours.

What the public version does differently from your computer:

| | On your computer | Public demo |
|---|---|---|
| Prices | Live from Yahoo Finance | Simulated and labelled |
| Advice | Your trained local AI | The rules engine (the website cannot reach your GPU) |
| Holdings | Saved on your computer | Private to each visitor, deleted after 24 hours |
| Limits | None | 60 holdings, 1 MB uploads, rate limits per visitor |

The backend picks its storage by itself: with no database address it uses the SQLite file on your computer, and with `DATABASE_URL` set it uses that Postgres database. On Vercel it also turns on the public safeguards automatically.

**1. The database (Neon).** neon.com, sign up, create a project called `stockadvisor`. On the project page, click Connect and copy the **connection string** (it starts with `postgresql://`).

**2. The API (Vercel project 1).** vercel.com, Add New, Project, import the GitHub repository, and set **Root Directory** to `backend`. Add two environment variables, then Deploy:

- `DATABASE_URL` = the Neon connection string
- `SA_CORS_ORIGINS` = `https://example.com` for now (step 4 fixes it)

When it is live, open `YOUR-API-ADDRESS/healthz`. It should show `{"ok":true}`.

**3. The website (Vercel project 2).** Add New, Project, import the same repository again, and set **Root Directory** to `frontend`. Add three environment variables, then Deploy:

- `NEXT_PUBLIC_API` = the API address from step 2 (no trailing slash)
- `NEXT_PUBLIC_PUBLIC_DEMO` = `1`
- `NEXT_PUBLIC_REPO_URL` = your GitHub repository address

**4. Let the website talk to the API.** In the API project, Settings, Environment Variables, set `SA_CORS_ORIGINS` to the website address from step 3 (like `https://stockadvisor-ui.vercel.app`, no trailing slash). Then Deployments, the three dots on the latest one, Redeploy. Values are only read at deploy time, so any change needs a redeploy. This applies to the `NEXT_PUBLIC_*` values of the website too.

Good to know:

- The first visit after a quiet spell is slower: the API wakes up (a few seconds) and the free database wakes after 5 minutes idle (about a second).
- Vercel's free plan is for non-commercial projects, which a portfolio is.
- The per-visitor rate limit works per running instance, so it slows abuse but is not airtight. The database free tier (1 GB) is the real ceiling.
- On your own computer, install with `pip install -r requirements-local.txt`. The plain `requirements.txt` is the lean list for the website.

## Known limits

- yfinance is unofficial and can break or rate-limit. Fundamentals coverage for IDX is thin.
- Reddit and GitHub scraping respect public endpoints only; set `GITHUB_TOKEN` for a higher rate limit. Twitter/X is not included because it has no free API.
- Broker CSV presets are header-alias based. If your file fails to parse, the error lists the headers it found.
- Sentiment uses VADER (English). Indonesian text is scored poorly; swap in an IndoBERT model in `scrapers.sentiment`.
- Stress tests and the frontier use historical data and simple assumptions.
