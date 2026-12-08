"""Sdílený chat: obrázky z chatu (přiložené, scratchpad) a model v odpovědi čtení."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from hub import cteni  # noqa: E402

IMG = "/home/hub/users/a/.cache/claude-tmp/claude-1/s/1/scratchpad/nahled.png"
PRILOHA = "/home/hub/users/a/.claude/hub-images/20261208-1-image.png"
CIZI = "/home/hub/users/a/.ssh/id_rsa.png"

d = tempfile.mkdtemp()
p = os.path.join(d, "x.jsonl")
radky = [
    {"type": "user", "message": {"role": "user", "content": "hele " + PRILOHA}},
    {"type": "assistant", "message": {"model": "claude-fable-5-2", "role": "assistant",
                                      "content": [{"type": "text", "text": "![x](" + IMG + ")"}]}},
]
with open(p, "w", encoding="utf-8") as fh:
    fh.write("\n".join(json.dumps(r) for r in radky) + "\n")
povolene = cteni.soubory_chatu(p)
assert IMG in povolene and PRILOHA in povolene, povolene
assert CIZI not in povolene
assert cteni.read(p, 0)["model"] == "claude-fable-5-2"
print("ok")
