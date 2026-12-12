"""How long are your training examples, in tokens, and would a given --max_len cut off the answer?

If an example is longer than --max_len, training silently truncates it from the END. The end is the model's JSON answer,
so the model would learn from half-finished answers and never learn to close the JSON. This script tells you how often
that would happen at each length, so you can pick --max_len on evidence instead of guessing.

Usage:  python check_lengths.py            (reads data/train.jsonl, uses the cached Qwen tokenizer)
"""
import argparse
import json

import numpy as np
from transformers import AutoTokenizer

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="Qwen/Qwen2.5-3B-Instruct")
ap.add_argument("--data", default="data/train.jsonl")
a = ap.parse_args()

tok = AutoTokenizer.from_pretrained(a.base)
rows = [json.loads(l) for l in open(a.data, encoding="utf-8")]
full, prompt = [], []
for r in rows:
    msgs = r["messages"]
    full.append(len(tok(tok.apply_chat_template(msgs, tokenize=False))["input_ids"]))
    prompt.append(len(tok(tok.apply_chat_template(msgs[:2], tokenize=False, add_generation_prompt=True))["input_ids"]))
full, prompt = np.array(full), np.array(prompt)

print(f"{len(rows)} examples")
print(f"total tokens   median {int(np.median(full))}   90th pct {int(np.percentile(full, 90))}   95th pct {int(np.percentile(full, 95))}   max {full.max()}")
print(f"prompt only    median {int(np.median(prompt))}   max {prompt.max()}   (answer is about {int(np.median(full - prompt))} tokens)")
print()
print("max_len   examples cut short   answer lost entirely")
for n in (512, 640, 768, 1024, 1536):
    print(f"{n:>7}   {np.mean(full > n):>17.0%}   {np.mean(prompt >= n):>20.0%}")
