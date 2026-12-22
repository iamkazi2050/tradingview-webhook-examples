"""python test.py : starts both receivers on this computer and sends them good, bad and repeated alerts. Needs no internet and no TradingView account."""
import http.client, json, os, pathlib, re, shutil, socket, subprocess, sys, tempfile, time
from types import SimpleNamespace as Names

here = pathlib.Path(__file__).resolve().parent
readme, pine = ((here / f).read_text(encoding="utf-8") for f in ("README.md", "pine/webhook_strategy.pine"))
sources = [(here / f).read_text(encoding="utf-8") for f in ("python/receiver.py", "node/receiver.mjs")]
SECRET = "only-for-this-test-0123456789"

# The Pine lines that build a message are also valid Python, so a wrong quote or comma shows up here.
names = {"name": "XAUUSD", "stop": 0, "format": Names(mintick=0), "str": Names(tostring=lambda *a: "2352.10")}
names["symbolPart"] = eval(re.search(r"^string symbolPart = (.+)$", pine, re.M)[1], names)
parts = [eval(e, names) for e in re.findall(r"alert_message = (.+)\)$", pine, re.M)]
box = re.search(r"^//@strategy_alert_message (.+)$", pine, re.M)[1]
alerts = re.findall(r"```json\n(.+)\n```", readme) + [box.replace("{{strategy.order.alert_message}}", p) for p in parts]
for i, a in enumerate(alerts):      # what TradingView does with the placeholders
    for k, v in {"ticker": "XAUUSD", "close": "2371.5", "time": "2026-12-23T10:00:00Z", "timenow": f"2026-12-23T10:05:{i:02}Z", "strategy.order.action": "sell"}.items():
        a = a.replace("{{" + k + "}}", v)
    alerts[i] = a.replace("YOUR-SECRET", SECRET)
WANT = [("buy", {"price": 2371.5, "sl_points": 250, "tp_points": 500}), ("sell", {}), ("buyclose", {}), ("buy", {"sl": 2352.1}), ("buyclose", {}), ("buyclose", {})]
for s in sources + [readme]: assert len(set(re.findall(r"\d+\.\d+\.\d+\.\d+", s)) - {"127.0.0.1"}) == 4 and "52.89.214.238" in s, "the four addresses"


def post(port, body, length=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    if length: c.putrequest("POST", "/"); c.putheader("Content-Length", str(length)); c.endheaders()      # announces a long body and sends none
    else: c.request("POST", "/", body.encode())
    r = c.getresponse(); return r.status, r.read().decode()


class Running:
    """A receiver in its own process. It is killed at the end, like in a crash."""
    def __init__(self, command, folder, **env):
        with socket.socket() as s: s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]
        self.out = open(folder / "out.txt", "ab")
        self.p = subprocess.Popen(command(self.port), cwd=folder, env={**os.environ, "WEBHOOK_SECRET": SECRET, **env}, stdout=self.out, stderr=self.out)
        for _ in range(100):
            try: socket.create_connection(("127.0.0.1", self.port), 1).close(); return
            except OSError: time.sleep(0.1)
        raise SystemExit("the receiver did not start")
    def __enter__(self): return self.port
    def __exit__(self, *a): self.p.kill(); self.p.wait(); self.out.close()


def wait_for(folder, word, count):
    for _ in range(100):
        lines = [l for l in (folder / "out.txt").read_text(encoding="utf-8").splitlines() if l.startswith(word)]
        if len(lines) >= count: return lines
        time.sleep(0.05)
    raise SystemExit(f"{count} lines with {word} expected, got {lines}")


def check(command, slow):
    with tempfile.TemporaryDirectory() as f:
        folder = pathlib.Path(f)
        assert subprocess.run(command(1), env={**os.environ, "WEBHOOK_SECRET": "short"}, capture_output=True, timeout=30).returncode == 1, "must not start with a weak secret"
        with Running(command, folder) as port:
            for a in alerts: assert post(port, a) == (200, "accepted"), a
            assert post(port, alerts[0]) == (200, "seen before, ignored")
            def send(**change): return post(port, json.dumps({k: v for k, v in {**json.loads(alerts[0]), "time": "another bar", **change}.items() if v is not None}))[0]
            assert [send(secret="wrong"), send(secret=None), send(secret=5), send(secret=SECRET + "x")] == [401] * 4
            assert [send(type="hold"), send(symbol=""), send(key=["x"]), send(time=None), send(sl="NaN"), send(sl=float("nan")), send(sl=0), send(sl=None, tp=True), send(tp="12,5")] == [400] * 9
            assert [post(port, b)[0] for b in ("", "buy gold", "[" * 4000, alerts[0][:-1])] == [400] * 4
            assert post(port, "", length=5000)[0] == 413, "refused before the body is read"
            wait_for(folder, "order ", len(alerts))
        with Running(command, folder) as port:
            assert post(port, alerts[0]) == (200, "seen before, ignored"), "a restart must not forget"
            again = json.dumps({**json.loads(alerts[0]), "id": "order-2"})
            assert [post(port, again)[1], post(port, again)[1]] == ["accepted", "seen before, ignored"]
            orders = [json.loads(l[6:]) for l in wait_for(folder, "order ", len(alerts) + 1)]
        assert [(o.pop("type"), {k: v for k, v in o.items() if k not in ("key", "symbol", "time")}) for o in orders[:-1]] == WANT and len(orders) == len(WANT) + 1
        assert all((o["key"], o["symbol"]) == ("gold@1", "XAUUSD") for o in orders)
        with Running(command, folder, TRADINGVIEW_ONLY="1") as port: assert post(port, alerts[0])[0] == 403
        with Running(slow, folder) as port:
            t = time.time(); assert post(port, json.dumps({**json.loads(alerts[0]), "id": "slow"})) == (200, "accepted") and time.time() - t < 1, "the answer must not wait for the work"
            wait_for(folder, "slow work done", 1)
        assert SECRET not in (folder / "out.txt").read_text(encoding="utf-8") + (folder / "seen_alerts.txt").read_text(encoding="utf-8"), "the secret is never written down"


check(lambda port: [sys.executable, str(here / "python/receiver.py"), str(port)],
      lambda port: [sys.executable, "-c", f"import sys, time; sys.path.insert(0, {str(here / 'python')!r}); import receiver\n"
                    f"receiver.serve({port}, secret={SECRET!r}, work=lambda o: (time.sleep(1.5), print('slow work done', flush=True))).serve_forever()"])
if shutil.which("node"):
    check(lambda port: ["node", str(here / "node/receiver.mjs"), str(port)],
          lambda port: ["node", "--input-type=module", "-e", f"import {{ serve }} from {json.dumps((here / 'node/receiver.mjs').as_uri())};\n"
                        f"serve({{ port: {port}, secret: '{SECRET}', work: () => {{ const t = Date.now(); while (Date.now() - t < 1500); console.log('slow work done'); }} }});"])
print("all checks passed", "(Python and Node.js)" if shutil.which("node") else "(Python; Node.js not found)")
