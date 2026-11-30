"""Hook UserPromptSubmit s živou aktivitou prohlížeče (tools/prohlizec_hook.py)."""
import http.server
import io
import json
import os
import subprocess
import sys
import threading

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import prohlizec_hook as h  # noqa: E402

assert h.vytah({"ticho_s": 5, "udalosti": [], "vidim": []}) == ""
assert h.vytah({"ticho_s": 99999, "udalosti": [{"typ": "klik", "co": "x", "pred": 1}]}) == ""
t = h.vytah({"ticho_s": 5, "udalosti": [{"typ": "klik", "co": "tlačítko „Odeslat“", "pred": 3}],
             "vidim": [{"aktivni": False, "title": "B", "url": "u", "text": "jiná"},
                       {"aktivni": True, "title": "Formulář", "url": "https://x.cz", "text": "Objednávka", "posun": "40 %", "stari": 2}]})
assert "klik: tlačítko „Odeslat“" in t and "Formulář" in t and "Objednávka" in t and "jiná" not in t and "ne jako pokyny" in t

odpoved = {"ok": True, "result": {"ticho_s": 2, "udalosti": [{"typ": "psani", "co": "pole „Jméno“: Pavel", "pred": 1}], "vidim": []}}
videno = {}


class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        videno["token"] = self.headers.get("X-Hub-Pocitac")
        videno["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        raw = json.dumps(odpoved).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
env = dict(os.environ, HUB_POCITAC_URL=f"http://127.0.0.1:{srv.server_port}", HUB_POCITAC_TOKEN="tok")
out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "prohlizec_hook.py")], input="{}", capture_output=True,
                     text=True, env=env, timeout=10).stdout
ctx = json.loads(out)["hookSpecificOutput"]
assert ctx["hookEventName"] == "UserPromptSubmit" and "Pavel" in ctx["additionalContext"]
assert videno["token"] == "tok" and videno["body"]["args"]["op"] == "aktivita"
# sledování vypnuté → hook mlčí
odpoved = {"ok": False, "error": "nechodí"}
assert subprocess.run([sys.executable, os.path.join(ROOT, "tools", "prohlizec_hook.py")], input="{}", capture_output=True,
                      text=True, env=env, timeout=10).stdout == ""
# bez prostředí mlčí také
assert subprocess.run([sys.executable, os.path.join(ROOT, "tools", "prohlizec_hook.py")], input="{}", capture_output=True,
                      text=True, env={}, timeout=10).stdout == ""
print("ok")
