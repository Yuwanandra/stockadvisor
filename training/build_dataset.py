"""Build a LoRA fine-tuning dataset (JSONL, chat format) from the advisor's own history.

Sources of training signal, best first:
  1. YOUR corrections: rows in `feedback` where you edited the action or gave +1/-1 (highest value).
  2. Approved decisions: advice you rated +1.
  3. Bootstrapped "teacher" examples from the rules engine on your own history (teaches format + discipline,
     not alpha). Enabled with --bootstrap. Cap them; they should not dominate.

The prompt is rebuilt EXACTLY like production (advisor.USER_TEMPLATE) so the adapter learns the real input shape.
Output: training/data/train.jsonl and eval.jsonl (90/10 split).

Honest limit: this teaches the model YOUR style, risk discipline and how to use evidence. It does not teach it to
predict prices. Evaluate it against held-out feedback, not against hindsight returns.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import advisor, analytics, db, portfolio, rag  # noqa: E402


def example(prompt: str, answer: dict) -> dict:
    return {"messages": [{"role": "system", "content": advisor.SYSTEM_PROMPT},
                         {"role": "user", "content": prompt},
                         {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}]}


def prompt_for(r: dict, snap: dict, prefs: dict) -> tuple[str, list[dict]]:
    ev_text, ev_docs = rag.evidence_block(r["ticker"], r["name"])
    p = advisor.USER_TEMPLATE.format(risk=prefs["risk"], horizon=prefs["horizon"], max_pos=prefs["max_pos"],
                                     facts=advisor.facts_text(r), ctx=advisor.ctx_text(snap), evidence=ev_text,
                                     actions="/".join(advisor.ACTIONS))
    return p, ev_docs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bootstrap", type=int, default=0, help="number of rule-engine teacher examples to add")
    ap.add_argument("--out", default=str(Path(__file__).parent / "data"))
    a = ap.parse_args()
    db.init()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    data: list[dict] = []

    # 1+2: human feedback on stored advice
    for fb in db.rows("SELECT * FROM feedback WHERE sid='local'"):
        adv = db.rows("SELECT payload, prefs FROM advice WHERE id=?", (fb["advice_id"],))
        if not adv:
            continue
        payload = json.loads(adv[0]["payload"]); prefs = json.loads(adv[0]["prefs"])
        d = next((x for x in payload["decisions"] if x["ticker"] == fb["ticker"]), None)
        if not d:
            continue
        if fb["edited_action"] or fb["rating"] == 1:
            final = {k: d[k] for k in ("action", "confidence", "target_weight", "summary", "reasoning", "risks")}
            final["evidence_used"] = d.get("evidence_used", [])
            if fb["edited_action"]:
                final["action"] = fb["edited_action"]
                final["summary"] = f"{fb['edited_action'].replace('_', ' ').title()}: {fb['comment'] or 'adjusted by the investor'}"
            # NOTE: the original facts are not stored per-decision; rebuild from current snapshot when possible.
            snap = analytics.snapshot(portfolio.list_all())
            r = next((h for h in snap.get("holdings", []) if h["ticker"] == d["ticker"]), None)
            if r:
                p, _ = prompt_for(r, snap, prefs)
                data.append(example(p, final))
    print(f"feedback-derived examples: {len(data)}")

    # 3: bootstrap
    if a.bootstrap:
        hs = portfolio.list_all()
        if len(hs) < 3:
            print("Add at least 3 holdings first (open the app and click 'Try a sample', or import your portfolio), then run this again.")
            sys.exit(1)
        rng = random.Random(0)
        for _ in range(a.bootstrap):
            sub = rng.sample(hs, k=max(3, min(len(hs), rng.randint(3, len(hs)))))
            prefs = {"risk": rng.choice(["low", "medium", "high"]), "horizon": rng.choice(["short", "medium", "long"]),
                     "max_pos": rng.choice([0.15, 0.2, 0.25, 0.35])}
            snap = analytics.snapshot(sub)
            for r in snap["holdings"]:
                p, docs = prompt_for(r, snap, prefs)
                dec = advisor.rule_decision(r, prefs, docs)
                data.append(example(p, dec))
        print(f"after bootstrap: {len(data)} examples")

    if len(data) < 20:
        print("Too few examples (<20). Use the app, give feedback (thumbs / edit action), or raise --bootstrap.")
        sys.exit(1)
    random.Random(1).shuffle(data)
    cut = max(1, int(len(data) * 0.9))
    for name, chunk in (("train", data[:cut]), ("eval", data[cut:])):
        with open(out / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for row in chunk:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {cut} train / {len(data) - cut} eval -> {out}")


if __name__ == "__main__":
    main()
