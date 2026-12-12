"""Turn the trained LoRA adapter into an Ollama model called 'stockadvisor'.

Simplest reliable route: Ollama can load a LoRA adapter on top of a base model via the Modelfile ADAPTER line, as long
as the base in Modelfile FROM is the same architecture the adapter was trained on (Qwen2.5-3B-Instruct).

Steps this script performs:
  1. (optional) merge nothing, just write a Modelfile pointing to the safetensors adapter directory
  2. run `ollama create stockadvisor -f Modelfile`
Then set  SA_OLLAMA_MODEL=stockadvisor  and restart the backend.

If `ollama create` rejects the adapter format, convert it to GGUF with llama.cpp:
  python llama.cpp/convert_lora_to_gguf.py --base Qwen/Qwen2.5-3B-Instruct adapters/stockadvisor-v1 --outfile adapter.gguf
and re-run with --gguf adapter.gguf
"""
import argparse
import shutil
import subprocess
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--adapter", default="adapters/stockadvisor-v1")
ap.add_argument("--gguf", default=None, help="path to adapter .gguf if safetensors is rejected")
ap.add_argument("--base", default="qwen2.5:3b-instruct", help="Ollama base model tag (must match training base)")
ap.add_argument("--name", default="stockadvisor")
a = ap.parse_args()

src = Path(a.gguf or a.adapter).resolve()
# Ollama's Modelfile mishandles paths with spaces and backslashes, so copy the adapter to a plain folder first.
dest = Path.home() / "stockadvisor_adapter"
if dest.exists():
    shutil.rmtree(dest)
if src.is_dir():
    shutil.copytree(src, dest)
    adapter = dest
else:
    dest.mkdir(parents=True)
    shutil.copy2(src, dest / src.name)
    adapter = dest / src.name
# On Windows, `ollama create` treats a FROM name containing ":" as a file path and fails. Give the base a colon-free alias.
alias = a.base.replace(":", "-").replace(".", "") + "-base"
mf = Path("Modelfile")
mf.write_text(f"""FROM {alias}
ADAPTER {adapter.as_posix()}
PARAMETER temperature 0.2
PARAMETER num_ctx 4096
""")
print("Adapter copied to", adapter)
print("Wrote", mf.resolve())
subprocess.run(["ollama", "pull", a.base], check=True)
subprocess.run(["ollama", "cp", a.base, alias], check=True)
subprocess.run(["ollama", "create", a.name, "-f", str(mf)], check=True)
print(f"\nDone. Run the backend with:  SA_OLLAMA_MODEL={a.name}")
