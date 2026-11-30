"""Živý hovor: token na živý přepis (hub/eleven.zeton_zive) — bez sítě."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from hub import eleven  # noqa: E402

eleven._key = lambda: "klic"
volano = []


def ok(key, method, path, body=None, raw=False):
    volano.append((key, method, path))
    return 200, {"token": "sutkw_abc"}


eleven._request = ok
assert eleven.zeton_zive() == "sutkw_abc"
assert volano == [("klic", "POST", "/v1/single-use-token/realtime_scribe")]

eleven._request = lambda *a, **k: (401, {"detail": {"status": "invalid_api_key"}})
try:
    eleven.zeton_zive()
    raise SystemExit("mělo selhat")
except RuntimeError as exc:
    assert str(exc)

eleven._key = lambda: ""
try:
    eleven.zeton_zive()
    raise SystemExit("mělo selhat bez klíče")
except RuntimeError as exc:
    assert "napoj" in str(exc)
print("ok")
