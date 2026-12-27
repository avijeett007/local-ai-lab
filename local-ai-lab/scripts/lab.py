#!/usr/bin/env python3
"""Local AI lab: one address for your apps, one button per model, and a meter for what it costs.

  lab.py                 run the gateway and dashboard (http://127.0.0.1:8090)
  lab.py switch <id>     load another model
  lab.py status          print the state as JSON

Standard library only. Listens on this computer only. Stores token counts and power, never the text of a request."""
import http.client, json, os, secrets, signal, sqlite3, subprocess, sys, threading, time, urllib.request as U
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.expanduser(os.environ.get("LAB_HOME", "~/.local-ai-lab"))
HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = threading.RLock()
S = {"state": "stopped", "model": None, "error": None, "since": time.time(), "in_flight": 0}
GPU = {}
PROC = {}


def config():
    with open(os.path.join(HOME, "lab.json"), encoding="utf-8") as f:
        return json.load(f)


def say(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ------------------------------------------------------------------ ledger: token counts and energy
def db():
    c = sqlite3.connect(os.path.join(HOME, "lab.db"), timeout=20)
    c.execute("CREATE TABLE IF NOT EXISTS req (ts REAL, model TEXT, bench INT, input INT, cached INT, output INT, gen_s REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS energy (hour INT PRIMARY KEY, wh REAL, seconds REAL)")
    return c


def record(model, bench, use, gen_s):
    """use: the usage block of an OpenAI or Anthropic answer."""
    out = use.get("completion_tokens", use.get("output_tokens")) or 0
    inp = use.get("prompt_tokens", use.get("input_tokens")) or 0
    cached = (use.get("prompt_tokens_details") or {}).get("cached_tokens") or use.get("cache_read_input_tokens") or 0
    with db() as c:
        c.execute("INSERT INTO req VALUES (?,?,?,?,?,?,?)", (time.time(), model, int(bench), inp, cached, out, gen_s))


def read_gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,power.draw,power.limit,memory.used,memory.total,utilization.gpu,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
        rows = [[x.strip() for x in l.split(",")] for l in r.stdout.splitlines()]
        num = lambda x: float(x) if x.replace(".", "", 1).isdigit() else 0.0
        if not rows:
            return {}
        return {"name": rows[0][0], "watts": sum(num(v[1]) for v in rows), "limit": sum(num(v[2]) for v in rows),
                "vram_used": sum(num(v[3]) for v in rows), "vram_total": sum(num(v[4]) for v in rows),
                "util": max(num(v[5]) for v in rows), "temp": max(num(v[6]) for v in rows)}
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return {}


def meter():
    last = time.time()
    while True:
        time.sleep(5)
        g, now = read_gpu(), time.time()
        GPU.clear(); GPU.update(g)
        if g:
            sec = min(now - last, 30)
            with db() as c:
                c.execute("INSERT INTO energy VALUES (?,?,?) ON CONFLICT(hour) DO UPDATE SET wh=wh+excluded.wh, seconds=seconds+excluded.seconds",
                          (int(now) // 3600 * 3600, g["watts"] * sec / 3600, sec))
        last = now


def costs(cfg):
    now, lt, out = time.time(), time.localtime(), {}
    midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
    cloud = cfg["cloud"]
    with db() as c:
        first = c.execute("SELECT MIN(hour) FROM energy").fetchone()[0] or now
        for name, since in (("Today", midnight), ("Last 7 days", now - 7 * 86400), ("Last 30 days", now - 30 * 86400)):
            start = max(since, first)
            days = max(0.0, now - start) / 86400
            n, i, o = c.execute("SELECT COUNT(*), COALESCE(SUM(input),0), COALESCE(SUM(output),0) FROM req WHERE bench=0 AND ts>=?", (start,)).fetchone()
            wh, sec = c.execute("SELECT COALESCE(SUM(wh),0), COALESCE(SUM(seconds),0) FROM energy WHERE hour>=?", (start // 3600 * 3600,)).fetchone()
            value = (i * cloud["input_per_million"] + o * cloud["output_per_million"]) / 1e6
            power = wh / 1000 * cfg["tariff_per_kwh"]
            hardware = cfg["hardware_cost"] / cfg["hardware_months"] / 30.44 * days
            out[name] = {"requests": n, "input": i, "output": o, "kwh": wh / 1000, "metered_hours": sec / 3600,
                         "cloud_value": value, "electricity": power, "hardware": hardware, "net": value - power - hardware}
    return out


# ------------------------------------------------------------------ engines
def engine_key(m):
    if m.get("key_env"):
        return os.environ.get(m["key_env"], "")
    p = os.path.join(HOME, "engine.key")
    if not os.path.exists(p):
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, secrets.token_hex(24).encode()); os.close(fd)
    with open(p) as f:
        return f.read().strip()


def headers(m):
    k = engine_key(m)
    return {**({"Authorization": "Bearer " + k} if k else {}), **m.get("headers", {})}


def healthy(m):
    try:
        with U.urlopen(U.Request(f"http://127.0.0.1:{m['port']}/v1/models", headers=headers(m)), timeout=5) as r:
            return r.status == 200 and bool(json.load(r).get("data"))
    except (OSError, ValueError):
        return False


def start(mid, m):
    env = {**os.environ, "API_KEY": engine_key(m), "LLAMA_API_KEY": engine_key(m)}
    if m["kind"] == "docker":
        name = "lab-" + mid
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        cmd = ["docker", "run", "-d", "--name", name, *(["--gpus", "all"] if m.get("gpu", True) else []),
               "-p", f"127.0.0.1:{m['port']}:{m.get('container_port', 8080)}", "--ulimit", "memlock=-1:-1", "--shm-size", "2g",
               "--security-opt", "no-new-privileges", "--log-opt", "max-size=50m", "-e", "API_KEY"]
        for v in m.get("volumes", []):
            cmd += ["-v", os.path.expanduser(v)]
        for k, v in m.get("env", {}).items():
            cmd += ["-e", f"{k}={v}"]
        r = subprocess.run([*cmd, m["image"], *m.get("command", [])], capture_output=True, text=True, env=env)
        if r.returncode:
            raise RuntimeError(r.stderr.strip()[-400:])
    elif m["kind"] == "process":
        log = open(os.path.join(HOME, mid + ".log"), "w")
        PROC[mid] = subprocess.Popen(m["command"], stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    elif m["kind"] != "external":
        raise RuntimeError(f"unknown kind {m['kind']!r}")


def alive(mid, m):
    if m["kind"] == "docker":
        r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", "lab-" + mid], capture_output=True, text=True)
        return r.stdout.strip() == "true"
    return m["kind"] == "external" or (mid in PROC and PROC[mid].poll() is None)


def stop(mid, m):
    if m["kind"] == "docker":
        subprocess.run(["docker", "stop", "-t", "60", "lab-" + mid], capture_output=True)
        subprocess.run(["docker", "rm", "-f", "lab-" + mid], capture_output=True)
    elif m["kind"] == "process" and mid in PROC:
        p = PROC.pop(mid)
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL); p.wait()


def put(state, model=None, error=None):
    with LOCK:
        S.update(state=state, model=model, error=error, since=time.time())
    say(state, model or "", error or "")


def switch(mid):
    """Stop the loaded model, then start the other one. Never both: a card holds one large model."""
    try:
        cfg = config()
        with LOCK:
            old = S["model"]
        put("switching", mid)
        end = time.time() + 120
        while S["in_flight"] and time.time() < end:       # let running answers finish
            time.sleep(0.5)
        if old and old in cfg["models"]:
            stop(old, cfg["models"][old])
        m = cfg["models"][mid]
        start(mid, m)
        end = time.time() + m.get("start_timeout_s", 1800)
        while time.time() < end:
            if healthy(m):
                if m["kind"] == "process" and not alive(mid, m):
                    raise RuntimeError(f"port {m['port']} is already used by another program")
                return put("ready", mid)
            if not alive(mid, m):
                raise RuntimeError("the engine stopped while starting; look at its log")
            time.sleep(2)
        raise RuntimeError("the engine did not become ready in time")
    except Exception as e:
        try:
            stop(mid, config()["models"][mid])
        except Exception as e2:
            say("cleanup:", e2)
        put("error", None, f"{mid}: {e}")


def ask_switch(mid):
    with LOCK:
        if mid not in config()["models"]:
            return 404, {"error": "no such model"}
        if S["state"] == "switching":
            return 409, {"error": "already switching"}
        if S["state"] == "ready" and S["model"] == mid:
            return 200, {"ok": True, "note": "already loaded"}
        S["state"] = "switching"
    threading.Thread(target=switch, args=(mid,), daemon=True).start()
    return 202, {"ok": True}


# ------------------------------------------------------------------ web
def results():
    rows = []
    try:
        with open(os.path.join(HOME, "results.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return list({r["label"]: r for r in rows if "label" in r}.values())      # the latest run of each label


def status():
    cfg = config()
    return {**S, "gpu": dict(GPU), "models": {k: v["name"] for k, v in cfg["models"].items()}, "costs": costs(cfg),
            "currency": cfg["currency"], "tariff": cfg["tariff_per_kwh"], "cloud": cfg["cloud"], "results": results()}


class Web(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

    def guard(self):
        """Only pages opened from this computer (or a name you allowed): stops other web sites from using your model."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host in ("127.0.0.1", "localhost", *config().get("allowed_hosts", [])):
            return True
        self.close_connection = True
        self.send(403, {"error": "unknown host name; add it to allowed_hosts in lab.json"})
        return False

    def do_GET(self):
        if not self.guard():
            return
        if self.path == "/":
            with open(os.path.join(HERE, "dashboard.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if self.path == "/api/status":
            return self.send(200, status())
        if self.path.startswith("/v1/"):
            return self.relay("GET", None)
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.guard():
            return
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if "json" not in (self.headers.get("Content-Type") or ""):        # a plain form post from another site ends here
            return self.send(415, {"error": "send application/json"})
        try:
            body = json.loads(raw)
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self.send(400, {"error": "not a JSON object"})
        if self.path == "/api/switch":
            return self.send(*ask_switch(str(body.get("model"))))
        if self.path.startswith("/v1/"):
            return self.relay("POST", body)
        self.send(404, {"error": "not found"})

    def relay(self, method, body):
        end = time.time() + 600
        while S["state"] == "switching" and time.time() < end:            # requests wait through a switch
            time.sleep(0.5)
        with LOCK:
            mid = S["model"] if S["state"] == "ready" else None
            if mid:
                S["in_flight"] += 1
        if not mid:
            return self.send(503, {"error": {"message": "no model is loaded; choose one on the dashboard"}})
        try:
            self.forward(method, body, mid, config()["models"][mid])
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True                                  # the app went away
        except (OSError, http.client.HTTPException) as e:
            self.close_connection = True
            say("engine error:", type(e).__name__, e)
            try:
                self.send(502, {"error": {"message": "the engine did not answer"}})
            except OSError:
                pass
        finally:
            with LOCK:
                S["in_flight"] -= 1

    def forward(self, method, body, mid, m):
        hidden = False
        if body is not None and body.get("stream") and self.path.startswith("/v1/chat/"):
            opt = body.get("stream_options") or {}
            hidden = not opt.get("include_usage")                         # we need the count; the app did not ask for it
            body["stream_options"] = {**opt, "include_usage": True}
        c = http.client.HTTPConnection("127.0.0.1", m["port"], timeout=3600)
        try:
            h = {"Content-Type": "application/json", **headers(m)}
            if self.headers.get("anthropic-version"):
                h["anthropic-version"] = self.headers["anthropic-version"]
            c.request(method, self.path, json.dumps(body).encode() if body is not None else None, h)
            r = c.getresponse()
            kind = r.getheader("Content-Type") or "application/json"
            bench = self.headers.get("X-Lab-Tag") == "bench"
            if "event-stream" not in kind:
                data = r.read()
                self.send(r.status, data, kind)
                try:
                    d = json.loads(data)
                    if method == "POST" and isinstance(d, dict) and isinstance(d.get("usage"), dict):
                        record(mid, bench, d["usage"], (d.get("timings") or {}).get("predicted_ms", 0) / 1000)
                except ValueError:
                    pass
                return
            self.send_response(r.status)
            self.send_header("Content-Type", kind); self.send_header("Connection", "close"); self.end_headers()
            self.close_connection = True
            use, first, last, skip = {}, None, None, False
            try:
                for line in r:
                    if line.startswith(b"data: {"):
                        try:
                            d = json.loads(line[6:])
                        except ValueError:
                            d = {}
                        u = d.get("usage") or (d.get("message") or {}).get("usage")
                        if u:
                            use.update({k: v for k, v in u.items() if v is not None})
                        if d.get("choices") or d.get("type") == "content_block_delta":
                            last = time.time(); first = first or last
                        elif u and hidden and "choices" in d:
                            skip = True; continue                         # our own usage line: not for the app
                    if skip and not line.strip():
                        skip = False; continue
                    self.wfile.write(line)
                    if not line.strip():
                        self.wfile.flush()
            finally:
                if use:
                    record(mid, bench, use, (last - first) if first and last else 0)
        finally:
            c.close()


def main():
    os.makedirs(HOME, exist_ok=True)
    if not os.path.exists(os.path.join(HOME, "lab.json")):
        sys.exit(f"Copy lab.example.json to {HOME}/lab.json and edit it first.")
    cfg = config()
    base = f"http://127.0.0.1:{cfg['port']}"
    if sys.argv[1:2] == ["status"]:
        print(json.dumps(json.load(U.urlopen(base + "/api/status", timeout=20)), indent=1)); return
    if sys.argv[1:2] == ["switch"] and len(sys.argv) == 3:
        req = U.Request(base + "/api/switch", json.dumps({"model": sys.argv[2]}).encode(), {"Content-Type": "application/json"})
        try:
            print(U.urlopen(req, timeout=20).read().decode())
        except U.HTTPError as e:
            sys.exit(e.read().decode())
        return
    if sys.argv[1:]:
        sys.exit(__doc__)
    db().close()
    web = ThreadingHTTPServer(("127.0.0.1", cfg["port"]), Web)
    web.daemon_threads = True
    threading.Thread(target=meter, daemon=True).start()
    if cfg.get("default"):
        ask_switch(cfg["default"])
    say("dashboard and API:", base)

    def quit_(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, quit_)
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for mid, m in config()["models"].items():                         # leave the card empty
            if mid == S["model"]:
                say("stopping", mid); stop(mid, m)


if __name__ == "__main__":
    main()
