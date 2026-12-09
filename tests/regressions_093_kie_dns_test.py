"""0.9.3: when *.kie.ai stops resolving, the Kie client falls back to Kie's published edge IP (offline test)."""
import os, pathlib, socket, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
calls = []
orig = socket.getaddrinfo


def fake(host, *a, **k):
    calls.append(host)
    if isinstance(host, str) and host.endswith("kie.ai"):
        raise socket.gaierror("nodename nor servname provided")
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, 443))]


socket.getaddrinfo = fake
os.environ["KIE_IP"] = "203.0.113.7"
from drama_studio.engine import kie  # noqa: E402,F401  (installs the fallback at import)

r = socket.getaddrinfo("api.kie.ai", 443)
assert r[0][4][0] == "203.0.113.7", r
assert calls == ["api.kie.ai", "203.0.113.7"], calls
try:
    socket.getaddrinfo("example.invalid.kie-not.com", 443)
except socket.gaierror:
    raise AssertionError("non-kie hosts must not be touched")
print("ALL PASS (2 checks)")
