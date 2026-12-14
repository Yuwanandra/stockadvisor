"""Turn the trained LoRA adapter into an Ollama model called 'stockadvisor'.

Simplest reliable route: Ollama can load a LoRA adapter on top of a base model via the Modelfile ADAPTER line, as long
as the base in Modelfile FROM is the same architecture the adapter was trained on (Qwen2.5-3B-Instruct).

Steps this script performs:
  1. (optional) merge nothing, just write a Modelfile pointing to the safetensors adapter directory
  2. run `ollama create stockadvisor -f Modelfile`
Then set  SA_OLLAMA_MODEL=stockadvisor  and restart the backend.

Ollama 0.34 on Windows rejected the safetensors adapter ("no Modelfile or safetensors files found"). The route that worked is
a GGUF adapter, converted with llama.cpp in a separate environment (its requirements replace torch, so never install them
into the training environment):
  python convert_lora_to_gguf.py --base-model-id Qwen/Qwen2.5-3B-Instruct --outtype f16 --outfile stockadvisor-lora.gguf adapters/stockadvisor-v1
then run this script with  --gguf stockadvisor-lora.gguf  (the file is copied next to the Modelfile and referenced by a
relative path, which is what worked).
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
if src.is_dir():
    # Ollama's Modelfile mishandles paths with spaces and backslashes, so copy the adapter to a plain folder first.
    dest = Path.home() / "stockadvisor_adapter"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    adapter_line = dest.as_posix()
    adapter = dest
else:
    # A GGUF file is copied next to the Modelfile and referenced by a relative path (absolute Windows paths failed).
    adapter = Path(src.name).resolve()
    if adapter != src:
        shutil.copy2(src, adapter)
    adapter_line = f"./{src.name}"
# On Windows, `ollama create` treats a FROM name containing ":" as a file path and fails. Give the base a colon-free alias.
alias = a.base.replace(":", "-").replace(".", "") + "-base"
mf = Path("Modelfile")
mf.write_text(f"""FROM {alias}
ADAPTER {adapter_line}
PARAMETER temperature 0.2
PARAMETER num_ctx 4096
""")
print("Adapter copied to", adapter)
print("Wrote", mf.resolve())
subprocess.run(["ollama", "pull", a.base], check=True)
subprocess.run(["ollama", "cp", a.base, alias], check=True)
subprocess.run(["ollama", "create", a.name, "-f", str(mf)], check=True)
print(f"\nDone. Run the backend with:  SA_OLLAMA_MODEL={a.name}")
