"""Compare the base model vs the tuned model on the held-out eval.jsonl.

Metrics (cheap and honest): valid-JSON rate, action agreement with the label, and mean absolute error of target weight.
Run with Ollama up:  python eval_adapter.py --models qwen2.5:3b-instruct stockadvisor
"""
import argparse
import json
import re

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("--models", nargs="+", required=True)
ap.add_argument("--data", default="data/eval.jsonl")
ap.add_argument("--url", default="http://localhost:11434")
a = ap.parse_args()

rows = [json.loads(l) for l in open(a.data, encoding="utf-8")]
print(f"{len(rows)} eval examples")
for model in a.models:
    ok = agree = n = 0
    mae = 0.0
    for r in rows:
        sysm, user, gold = r["messages"][0]["content"], r["messages"][1]["content"], json.loads(r["messages"][2]["content"])
        try:
            resp = httpx.post(f"{a.url}/api/chat", timeout=300, json={"model": model, "stream": False, "format": "json",
                              "options": {"temperature": 0}, "messages": [{"role": "system", "content": sysm}, {"role": "user", "content": user}]})
            out = json.loads(re.search(r"\{.*\}", resp.json()["message"]["content"], re.S).group(0))
            ok += 1
            agree += out.get("action") == gold["action"]
            mae += abs(float(out.get("target_weight", 0)) - gold["target_weight"])
        except Exception:  # noqa: BLE001
            pass
        n += 1
    print(f"{model:32s} valid-JSON {ok / n:6.1%}   action-agreement {agree / n:6.1%}   weight-MAE {mae / max(ok, 1):.3f}")
