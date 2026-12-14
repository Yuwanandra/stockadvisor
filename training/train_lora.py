"""QLoRA fine-tuning sized for an 8 GB laptop GPU (RTX 4060).

Memory plan (Qwen2.5-3B-Instruct): 4-bit base ~2.5 GB + LoRA r=16 + 8-bit paged optimizer + gradient
checkpointing + 832-token sequences + batch 1 (grad-accum 16)  ->  about 6.6 GB VRAM on an RTX 4060 (8.2 GB). Longer
sequences made the driver spill into shared memory and training crashed or crawled. Run check_lengths.py first so --max_len
is above your longest example (a prompt that is cut loses the answer). A 7B model does NOT fit reliably for training on
8 GB, so we train 3B and serve it quantised via Ollama. If you hit OOM: lower --rank to 8, or close other GPU apps (browser
hardware acceleration uses VRAM). Quit Ollama while training.

Works across trl versions: argument names that changed between releases are detected at runtime.

Usage:  python train_lora.py --data data --out adapters/stockadvisor-v1
"""
from __future__ import annotations

import argparse
import dataclasses
import inspect

import torch
from datasets import load_dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-3B-Instruct")
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="adapters/stockadvisor-v1")
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--max_len", type=int, default=832)
    a = ap.parse_args()

    if not torch.cuda.is_available():
        raise SystemExit("No CUDA GPU found. Install the CUDA build of PyTorch, or train on a rented GPU (see README).")
    print("GPU:", torch.cuda.get_device_name(0), f"{torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")

    tok = AutoTokenizer.from_pretrained(a.base)
    tok.pad_token = tok.pad_token or tok.eos_token
    bf16 = torch.cuda.is_bf16_supported()
    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                             bnb_4bit_compute_dtype=torch.bfloat16 if bf16 else torch.float16)
    model = AutoModelForCausalLM.from_pretrained(a.base, quantization_config=bnb, device_map={"": 0},
                                                 torch_dtype=torch.bfloat16 if bf16 else torch.float16)
    model.config.use_cache = False

    lora = LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])

    # Render chat messages to plain text ourselves so this works on any trl version.
    ds = load_dataset("json", data_files={"train": f"{a.data}/train.jsonl", "eval": f"{a.data}/eval.jsonl"})
    ds = ds.map(lambda r: {"text": tok.apply_chat_template(r["messages"], tokenize=False)}, remove_columns=ds["train"].column_names)

    wanted = dict(
        output_dir=a.out, num_train_epochs=a.epochs, learning_rate=a.lr, lr_scheduler_type="cosine", warmup_ratio=0.05,
        per_device_train_batch_size=1, per_device_eval_batch_size=1, gradient_accumulation_steps=16,
        gradient_checkpointing=True, optim="paged_adamw_8bit", bf16=bf16, fp16=not bf16,
        logging_steps=5, eval_strategy="epoch", evaluation_strategy="epoch", save_strategy="epoch", save_total_limit=2,
        report_to="none", dataset_text_field="text", max_seq_length=a.max_len, max_length=a.max_len,
    )
    fields = {f.name for f in dataclasses.fields(SFTConfig)}
    kw = {k: v for k, v in wanted.items() if k in fields}
    if "eval_strategy" in kw:  # prefer the new name, drop the deprecated duplicate
        kw.pop("evaluation_strategy", None)
    if "max_seq_length" in kw:
        kw.pop("max_length", None)
    dropped = sorted(set(wanted) - set(kw))
    if dropped:
        print("Note: this trl version ignores:", ", ".join(dropped))
    cfg = SFTConfig(**kw)

    params = inspect.signature(SFTTrainer.__init__).parameters
    tok_arg = {"processing_class": tok} if "processing_class" in params else {"tokenizer": tok}
    extra = {}
    if "max_seq_length" not in fields and "max_seq_length" in params:
        extra["max_seq_length"] = a.max_len
    if "dataset_text_field" not in fields and "dataset_text_field" in params:
        extra["dataset_text_field"] = "text"

    trainer = SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["eval"], peft_config=lora, **tok_arg, **extra)
    trainer.train()
    trainer.save_model(a.out)
    tok.save_pretrained(a.out)
    print("Saved LoRA adapter to", a.out, "\nNext: python export_to_ollama.py --adapter", a.out)


if __name__ == "__main__":
    main()
