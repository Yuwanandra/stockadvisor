# StockAdvisor

A stock portfolio assessor that explains itself. Upload your holdings, see what they mean in plain language, and get a call on each position (buy more, hold, trim or sell) from a language model I fine-tuned on a laptop GPU.

**Live demo:** https://stockadvisor-ui.vercel.app (simulated prices, rules-engine advice; see [the demo](#the-public-demo))

Not financial advice. It summarizes evidence and risk from past prices and public information. It does not predict prices.

![Overview page with the portfolio value, health score and key figures](docs/screenshots/02-overview.png)

## Why I built it

I wanted a tool that checks a whole portfolio across Indonesian, US, global and crypto holdings and then explains itself. Every chart says what it shows, how to read it and why it matters, so someone who doesn't read finance charts can still follow it. I also wanted to see how far a small local model can go when it is handed computed numbers and retrieved evidence instead of being asked to guess.

## What it does

| Area | How it works |
|---|---|
| Portfolio input | CSV or Excel upload with presets for Stockbit, IPOT, Indo Premier, Ajaib and Bibit (lot to share conversion included), or a manual form |
| Markets | IDX (`BBCA.JK`), US stocks and ETFs, global exchange suffixes (`.T`, `.HK`, `.SI` and others) and crypto (`BTC-USD`), all converted to one base currency (IDR by default) |
| Filters | Country, currency, asset type, sector, risk level and time range. Every chart and the advice respect them |
| Visualizations (15 charts) | Growth against a benchmark, drawdown, allocation (five views), holdings map, monthly heatmap, correlation, risk against money share, efficient-frontier cloud, stress tests, money flow (four views), sentiment by source and a technical scorecard |
| Explanations | Each chart's headline is a conclusion computed from your numbers (for example "GOTO.JK is 59% of your money but 71% of your risk"), with a margin note: what you see, how to read it, why it matters. The same text goes into the PDF |
| Evidence | RSS feeds (Indonesian and global media), Reddit public JSON, GitHub repository search and any raw CSV links you list in `SA_GITHUB_DATASETS`. Each document carries a trust tier: official, media, social or github |
| Advisor | Numbers are computed in code. The model interprets them and writes its reasoning as JSON: action, confidence, target weight, risks and the sources it used. If the model is unavailable, a transparent rules engine gives the same output, and each card says which one wrote it |
| Report | One-click PDF of the whole review, charts and explanations included |
| Design | Two-ink print look (ultramarine and orange-red on paper, teal for gains), one scrolling story in six chapters, light and dark themes, fonts bundled so it works offline |

### What it looks like

The explanations sit next to each chart, not behind a help icon.

![What you own: allocation donut, holdings map and table, each with a margin note](docs/screenshots/03-what-you-own.jpg)

![What could hurt: stress tests and risk against money share, each with a margin note](docs/screenshots/04-what-could-hurt.jpg)

Each holding gets a call, the signals behind it, and where the target weight sits against the current one. The buttons at the bottom of each card are how the model learns from you.

![What to do: per-holding calls with reasoning and a feedback row](docs/screenshots/06-advice.jpg)

<p>
  <img src="docs/screenshots/07-dark.png" alt="Dark theme" width="62%">
  <img src="docs/screenshots/08-mobile.png" alt="Mobile layout" width="30%">
</p>

The screenshots use simulated prices, which is why a banner says so.

## How it works

```mermaid
flowchart LR
  H["Holdings (CSV, Excel, manual)"] --> API["FastAPI backend"]
  PR["Prices (yfinance)"] --> API
  API --> AN["Analytics: risk, flow, stress tests"]
  SRC["News, Reddit, GitHub data"] --> RAG["RAG index with trust tiers"]
  AN --> ADV["Advisor"]
  RAG --> ADV
  ADV -->|"local LLM via Ollama"| OUT["Calls with reasoning and sources"]
  ADV -->|"fallback"| RULES["Rules engine"]
  RULES --> OUT
  OUT --> UI["Next.js frontend and PDF report"]
  AN --> UI
```

A few decisions shaped it:

- **The model never does the math.** Weights, returns, volatility, correlations and stress tests are computed in pandas and NumPy. The model only reads those figures and the retrieved evidence, then writes the reasoning. That keeps the numbers right even when the model is small.
- **Evidence carries a trust tier.** An article from a regulator and a Reddit thread are not equal, so the retriever labels each document and the prompt shows the tier to the model.
- **The rules engine does three jobs.** It is the fallback when the model is down, a baseline to compare the model against, and the teacher that generates training examples.
- **Nothing is passed off as real.** When live prices can't be fetched, synthetic ones are used and the interface says so on every page and in the PDF.
- **Retrieval degrades gracefully.** ChromaDB with MiniLM embeddings if installed, TF-IDF otherwise, with ticker-aware matching either way.

## Training the model

The base is Qwen2.5-3B-Instruct, fine-tuned with QLoRA so it fits an RTX 4060 with 8 GB of VRAM. A 7B model does not fit for training on that card.

| Setting | Value |
|---|---|
| Quantization | 4-bit nf4 with double quantization |
| LoRA | rank 16, alpha 32, all attention and MLP projections |
| Batch | 1, with gradient accumulation of 16 |
| Memory savers | gradient checkpointing, paged 8-bit AdamW |
| Sequence length | 832 tokens |
| Run | 144 steps over 2 epochs, about 1 hour 13 minutes |
| Peak memory | about 6.6 GB of 8.2 GB |
| Data | 1,280 examples (1,152 train, 128 held out): 8 from my own feedback, the rest generated by the rules engine |

### Results

Measured on the 128 held-out examples, with the base model and the tuned model served through Ollama:

| | Base Qwen2.5-3B | StockAdvisor |
|---|---|---|
| Valid JSON | 97.7% | 100% |
| Same action as the rules engine | 44.5% | 72.7% |
| Target weight error (mean absolute, as a fraction of the portfolio) | 4.210 | 0.043 |

The tuned model learned the output format and most of the rules. A weight error above 1 means the base model often answered on the wrong scale, such as 24 instead of 0.24. The 72.7% is agreement with a deterministic teacher, so it says the model learned the rules imperfectly. It does not say the advice beats the market, and I treat the model as a second opinion next to the rules.

### What went wrong on the way

- **Prompts that were too long.** At first, every example was cut by the sequence limit and the answer at the end of each prompt was lost. `check_lengths.py` now reports how many examples a limit would cut, and I shortened the retrieved evidence so the prompts fit.
- **GPU memory spill.** Longer sequences pushed the driver into shared memory and training crashed or crawled. 832 tokens fit in dedicated memory.
- **Dependency clashes.** An unpinned install replaced the CUDA build of PyTorch with a CPU one, and a NumPy 2 requirement broke the scikit-learn import. The training requirements are pinned to versions that work together.
- **Ollama on Windows.** A model name containing a colon is treated as a file path, and the safetensors adapter was rejected. The working route is a colon-free alias for the base model and a GGUF adapter converted with llama.cpp. `export_to_ollama.py` does the first part and takes the GGUF file with `--gguf`.

## Run it locally

You need Python 3.10 or newer and Node 20 or newer.

```bash
# 1. backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-local.txt
uvicorn app.main:app --port 8000

# 2. frontend (new terminal)
cd frontend
npm install
npm run dev                                            # http://localhost:3000
```

Click **Try sample** to explore before importing your own data. With no internet, `SA_DEMO=always` runs everything on labelled synthetic prices.

The local AI is optional. Without it the rules engine writes the advice:

```bash
ollama pull qwen2.5:3b-instruct
set SA_OLLAMA_MODEL=qwen2.5:3b-instruct                # Linux and macOS: export SA_OLLAMA_MODEL=...
```

Tests run offline on synthetic data: `cd backend && python -m pytest`.

### Train your own adapter

Use a separate environment that has the CUDA build of PyTorch. The pins in `training/requirements.txt` leave it alone.

```bash
cd training
pip install -r requirements.txt
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # must show +cu121 and True
python build_dataset.py --bootstrap 200      # your feedback plus rules-engine examples
python check_lengths.py                      # pick --max_len above the longest example
python train_lora.py                         # QLoRA on Qwen2.5-3B, about 6.6 GB of VRAM
```

Importing into Ollama on Windows needs a GGUF adapter. Convert it in a **separate** environment, because llama.cpp's requirements replace PyTorch:

```bash
git clone --depth 1 https://github.com/ggml-org/llama.cpp
cd llama.cpp
pip install -r requirements/requirements-convert_lora_to_gguf.txt
python convert_lora_to_gguf.py --base-model-id Qwen/Qwen2.5-3B-Instruct --outtype f16 --outfile stockadvisor-lora.gguf ../adapters/stockadvisor-v1
```

Back in the training environment:

```bash
python export_to_ollama.py --gguf stockadvisor-lora.gguf      # creates the Ollama model "stockadvisor"
python eval_adapter.py --models qwen2.5:3b-instruct stockadvisor
set SA_OLLAMA_MODEL=stockadvisor
```

Fine-tuning teaches the model your preferences, the output format and how to weigh evidence. It does not teach it to beat the market. Examples from the rules engine teach format, so real feedback (the agree, disagree and "I would rather" buttons) should become the majority over time.

## The public demo

The demo runs on free plans: the website and the Python API on Vercel, and a small Postgres database on Neon. Visitors can upload their own holdings. Each visitor only sees their own, and it is deleted after 24 hours.

| | On your computer | Public demo |
|---|---|---|
| Prices | Live from Yahoo Finance | Simulated and labelled |
| Advice | Your trained local model | The rules engine, because the website can't reach a local GPU |
| Holdings | Saved on your computer | Private to each visitor, deleted after 24 hours |
| Limits | None | 60 holdings, 1 MB uploads, rate limits per visitor |

The backend chooses its storage by itself: with no database address it uses a SQLite file, and with `DATABASE_URL` set it uses that Postgres database. On Vercel it also switches on the public safeguards.

To deploy your own copy:

1. **Database.** On neon.com, create a project and copy its connection string (it starts with `postgresql://`).
2. **API.** On vercel.com, import the repository as a project with **Root Directory** `backend`. Set `DATABASE_URL` to the Neon string and `SA_CORS_ORIGINS` to a placeholder such as `https://example.com`. In the project's Functions settings, pick the region closest to your database. Deploy, then check that `YOUR-API-ADDRESS/healthz` returns `{"ok":true}`.
3. **Website.** Import the same repository again with **Root Directory** `frontend`. Set `NEXT_PUBLIC_API` to the API address (no trailing slash), `NEXT_PUBLIC_PUBLIC_DEMO` to `1` and `NEXT_PUBLIC_REPO_URL` to your repository address. Deploy.
4. **Connect them.** Set `SA_CORS_ORIGINS` on the API project to the website's address and redeploy the API. Environment values are read at deploy time, so every change needs a redeploy. That includes the `NEXT_PUBLIC_*` values on the website.

The first visit after a quiet spell is slower while the API and the free database wake up. The per-visitor rate limit works per running instance, so it slows abuse but isn't airtight.

## Project structure

```
backend/
  app/            FastAPI app: analytics, market data, scrapers, RAG, advisor, PDF report
  tests/          offline tests, including a two-visitor isolation test
  index.py        entry point for Vercel
frontend/         Next.js 15 and React 19, Recharts for the charts
training/         dataset builder, QLoRA training, GGUF export to Ollama, evaluation
docs/screenshots/ images used in this README
```

**Built with:** FastAPI, pandas, NumPy, scikit-learn, yfinance, VADER, ReportLab and Matplotlib; SQLite locally and Postgres (Neon) online; ChromaDB or TF-IDF for retrieval; Ollama for serving; transformers, PEFT, TRL and bitsandbytes for training; Next.js, React and Recharts for the interface.

## Known limits

- yfinance is unofficial and can break or rate-limit. Fundamentals coverage for IDX is thin.
- Reddit and GitHub scraping use public endpoints only. Set `GITHUB_TOKEN` for a higher rate limit. X (Twitter) is not included because it has no free API.
- Broker presets match on header names. If a file fails to parse, the error lists the headers it found.
- Sentiment uses VADER, which is built for English. Indonesian text scores poorly, and an IndoBERT model could replace it in `scrapers.sentiment`.
- Stress tests and the efficient frontier use historical data and simple assumptions.
- The money-flow figures describe the whole market for each asset, not your share of it.
