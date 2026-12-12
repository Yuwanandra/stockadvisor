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
pip install -r requirements.txt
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

This puts a public demo online: the website on Vercel and the API on Render, both on free plans. Anyone can open it and upload their own holdings. Each visitor only sees their own, and it is deleted after 24 hours.

What the public version does differently from your computer:

| | On your computer | Public demo |
|---|---|---|
| Prices | Live from Yahoo Finance | Simulated and labelled (set `SA_DEMO=auto` on Render to try live) |
| Advice | Your trained local AI | The rules engine (the website cannot reach your GPU) |
| Holdings | Saved on your computer | Private to each visitor, wiped after 24 hours and on every restart |
| Limits | None | 60 holdings, 1 MB uploads, rate limits per visitor |

**1. Put the code on GitHub.** In the `stockadvisor` folder (the one with `backend`, `frontend` and `render.yaml`):

```
git init
git add .
git commit -m "StockAdvisor"
git branch -M main
git remote add origin https://github.com/YOUR-NAME/stockadvisor.git
git push -u origin main
```

Create the empty repository on github.com first. `.gitignore` already keeps your trained adapter, your data folder and any `.env` files out.

**2. Backend on Render.** render.com, New, Blueprint, pick the repository, Apply. When it is live, copy its address (like `https://stockadvisor-api.onrender.com`).

**3. Website on Vercel.** vercel.com, Add New, Project, import the repository, and set **Root Directory** to `frontend`. Add three environment variables, then Deploy:

- `NEXT_PUBLIC_API` = the Render address from step 2
- `NEXT_PUBLIC_PUBLIC_DEMO` = `1`
- `NEXT_PUBLIC_REPO_URL` = your GitHub repository address

**4. Let the website talk to the API.** In Render, open the service, Environment, set `SA_CORS_ORIGINS` to your Vercel address (like `https://stockadvisor.vercel.app`, no trailing slash), and save. Render restarts.

If you change a `NEXT_PUBLIC_*` value later, redeploy on Vercel, because those are fixed at build time.

Good to know: the free Render service sleeps after about 15 minutes without visitors, so the first visit afterwards takes around a minute. Put a line about that on your portfolio page. Do not set `SA_PUBLIC` on your own computer.

## Known limits

- yfinance is unofficial and can break or rate-limit. Fundamentals coverage for IDX is thin.
- Reddit and GitHub scraping respect public endpoints only; set `GITHUB_TOKEN` for a higher rate limit. Twitter/X is not included because it has no free API.
- Broker CSV presets are header-alias based. If your file fails to parse, the error lists the headers it found.
- Sentiment uses VADER (English). Indonesian text is scored poorly; swap in an IndoBERT model in `scrapers.sentiment`.
- Stress tests and the frontier use historical data and simple assumptions.
