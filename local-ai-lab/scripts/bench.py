#!/usr/bin/env python3
"""Benchmark the loaded model: speed, energy and small graded tasks. Needs lab.py running (or any OpenAI-style server).

  bench.py --label "dense 27B"  [--think] [--rounds 3] [--url http://127.0.0.1:8090/v1] [--long 20000]

Results are added to ~/.local-ai-lab/results.jsonl and appear on the dashboard. Model-written code runs only in a
container without network access; without Docker those tasks are skipped. LAB_API_KEY is sent as the key if set."""
import argparse, json, os, re, shutil, statistics, subprocess, sys, threading, time, urllib.request as U

HOME = os.path.expanduser(os.environ.get("LAB_HOME", "~/.local-ai-lab"))
SANDBOX = os.environ.get("LAB_SANDBOX", "python:3.12-slim")


class Power(threading.Thread):
    """Average card power while something runs."""
    def __init__(self):
        super().__init__(daemon=True); self.w, self.end = [], threading.Event()

    def run(self):
        while not self.end.wait(0.5):
            try:
                o = subprocess.run(["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5).stdout
                self.w.append(sum(float(x) for x in o.split()))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass

    def mean(self):
        self.end.set(); self.join()
        return statistics.mean(self.w) if self.w else None


def ask(a, prompt, limit, think=False, temperature=0.3):
    body = {"model": a.model, "messages": [{"role": "user", "content": prompt}], "max_tokens": limit + (2048 if think else 0),
            "temperature": temperature, "stream": True, "stream_options": {"include_usage": True},
            "chat_template_kwargs": {"enable_thinking": think}}
    if think:
        body["reasoning_budget_tokens"] = 2048
    h = {"Content-Type": "application/json", "X-Lab-Tag": "bench"}
    if os.environ.get("LAB_API_KEY"):
        h["Authorization"] = "Bearer " + os.environ["LAB_API_KEY"]
    text, use, t0, first, last = "", {}, time.time(), None, None
    with U.urlopen(U.Request(a.url + "/chat/completions", json.dumps(body).encode(), h), timeout=1800) as r:
        for line in r:
            if not line.startswith(b"data: {"):
                continue
            d = json.loads(line[6:])
            if d.get("error"):
                raise RuntimeError(d["error"])
            use = d.get("usage") or use
            for c in d.get("choices", []):
                delta = c.get("delta") or {}
                if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                    last = time.time(); first = first or last
                    text += delta.get("content") or ""
    return {"text": re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip(), "out": use.get("completion_tokens") or 0,
            "in": use.get("prompt_tokens") or 0, "wait": (first or time.time()) - t0, "gen": (last - first) if first else 0}


def refused(e):
    """The server said no to this one request, most often because it does not fit in the context."""
    if e.code not in (400, 413, 422):
        raise e
    return "server refused: " + e.read().decode(errors="replace")[:160]


def code(answer):
    m = re.findall(r"```(?:python|py)?\s*\n(.*?)```", answer, re.S)
    return m[-1] if m else answer


def sandbox(program):
    """Run untrusted code with no network, none of your files, little memory and a time limit."""
    name = f"lab-bench-{os.getpid()}-{time.time_ns()}"
    try:
        r = subprocess.run(["docker", "run", "-i", "--rm", "--name", name, "--network", "none", "--memory", "256m", "--pids-limit", "64", "--read-only",
                            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534", SANDBOX, "timeout", "20", "python3", "-I", "-"],
                           input=program, capture_output=True, text=True, timeout=60)
        return r.stdout.strip().endswith("ALL-PASSED")
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        return False


def as_json(t):
    m = re.search(r"\{.*\}", t, re.S)
    return json.loads(m.group(0)) if m else {}


def last_line(t):
    return re.sub(r"[*`.]+$|^[*`]+", "", t.strip().splitlines()[-1].strip()).strip() if t.strip() else ""


def invoice_ok(t):
    d = as_json(t)
    return "marlow" in str(d.get("name")).lower() and float(str(d.get("amount")).replace(",", "")) == 1284.5 and d.get("due") == "2026-05-03"


def fruit_ok(t):
    l = [x.strip() for x in t.strip().splitlines()]
    return len(l) == 3 and l == sorted(l) and all(re.fullmatch(r"[a-z ]+", x) for x in l)


def income_ok(t):
    n = re.findall(r"\d+(?:\.\d+)?", last_line(t).replace(",", ""))
    return bool(n) and float(n[-1]) == 3834.0


LOG = "\n".join(f"2026-03-{1 + i % 28:02d} 10:{i % 60:02d} order {4000 + i} status {'FAILED' if i in (37, 122, 251) else 'ok'} total {20 + i % 70}.00" for i in range(300))
TASKS = [
    ("extract", "Return only JSON with keys name, amount (number), due (YYYY-MM-DD). Text: 'Invoice from Marlow Prints, 1,284.50 pounds, please pay by the 3rd of May 2026.'", invoice_ok),
    ("routing", "Rules, first match wins: 1) mentions a legal threat -> LEGAL. 2) cannot log in -> ACCESS. 3) asks for money back -> BILLING. 4) otherwise -> GENERAL.\n"
     "Message: 'I can't sign in, I want a refund, and my solicitor will write to you on Monday.'\nAnswer with the one word only.", lambda t: last_line(t).upper() == "LEGAL"),
    # 240 -> 228 + 20 = 248 -> 235.6 + 20 = 255.6 subscribers x 15 = 3834
    ("arithmetic", "A shop has 240 subscribers paying 15 a month. Each month 5% leave, then 20 new ones join. Do not round. What is the monthly income after 2 months? End with only the number on the last line.", income_ok),
    ("logic", "Ada, Ben and Cy each own one pet: a cat, a dog or a fish. Ada is allergic to fur. Ben does not own the dog. Who owns the dog? End with only the name on the last line.", lambda t: last_line(t).lower() == "cy"),
    ("needles", LOG + "\n\nList the order numbers with status FAILED, as comma-separated numbers and nothing else.", lambda t: re.findall(r"\d+", t) == ["4037", "4122", "4251"]),
    ("instructions", "Write exactly three lines. Each line is one fruit, lower case, in alphabetical order, no numbering, no other text.", fruit_ok),
]
CODE = [
    ("code: duration", "Write a Python function parse_duration(s) that turns strings such as '1h30m', '45s', '2h', '1h 5s' into seconds (int). Units h, m, s, each at most once and in that order; spaces between parts are allowed. "
     "Anything else, including '', '5' and '3x', raises ValueError. Reply with one Python code block.",
     "ok=[('1h30m',5400),('45s',45),('2h',7200),('1h 5s',3605),('90m',5400),('0s',0)]\nfor a,b in ok: assert parse_duration(a)==b,a\nfor bad in ['','5','3x','1m1h','1h1h','h',' ']:\n    try: parse_duration(bad)\n    except ValueError: continue\n    raise SystemExit('no error for '+repr(bad))"),
    ("code: intervals", "Write a Python function merge(intervals) that merges overlapping or touching [start, end] lists and returns them sorted. It must not change its input. Reply with one Python code block.",
     "x=[[5,7],[1,3],[3,4]]\nassert [list(i) for i in merge(x)]==[[1,4],[5,7]]\nassert x==[[5,7],[1,3],[3,4]]\nassert list(merge([]))==[]\nassert [list(i) for i in merge([[1,10],[2,3]])]==[[1,10]]"),
    ("code: bug fix", "Fix the bug and reply with the whole corrected function in one Python code block. It must return the page as a list; pages start at 1.\n\ndef page(items, number, size):\n    start = number * size\n    return items[start:start + size - 1]",
     "a=list(range(10))\nassert page(a,1,3)==[0,1,2]\nassert page(a,2,3)==[3,4,5]\nassert page(a,4,3)==[9]\nassert page(a,5,3)==[]"),
]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--label", required=True); p.add_argument("--url", default="http://127.0.0.1:8090/v1"); p.add_argument("--model", default="local")
    p.add_argument("--think", action="store_true"); p.add_argument("--rounds", type=int, default=1)
    p.add_argument("--long", type=int, default=20000, help="tokens in the reading test, 0 to skip")
    p.add_argument("--no-save", action="store_true")
    a = p.parse_args()
    a.url = a.url.rstrip("/")

    print("Warming up", flush=True); ask(a, "Say hi.", 8)
    pw = Power(); pw.start(); runs = []
    for q, n in (("Explain to a teenager how a bicycle stays upright, in about 300 words.", 500),
                 ("Write a Python class for a small library: add, lend, return and search books. Include docstrings.", 700)):
        r = ask(a, q, n, temperature=0.7); runs.append(r)
        print(f"  wrote {r['out']} tokens at {(r['out'] - 1) / max(r['gen'], .01):.1f} tok/s", flush=True)
    watts = pw.mean()
    tps = sum(r["out"] - 1 for r in runs) / max(sum(r["gen"] for r in runs), .01)
    kwh = watts / 1000 * (1e6 / tps) / 3600 if watts and tps > 0 else None

    read = None
    if a.long:
        text = f"Run {time.time_ns()}.\n" + "\n".join(f"Line {i}: request {i} handled with status 200 in {30 + i % 50} ms." for i in range(a.long // 22))
        try:
            r = ask(a, text + "\n\nWhat status do these lines show? One word.", 8)
            read = r["in"] / max(r["wait"], .01)
            print(f"  read {r['in']} tokens at {read:.0f} tok/s", flush=True)
        except U.HTTPError as e:
            print("  reading test skipped,", refused(e), "| try a smaller --long", flush=True)

    docker = False
    if shutil.which("docker"):
        docker = subprocess.run(["docker", "image", "inspect", SANDBOX], capture_output=True).returncode == 0
        if not docker:
            print(f"Getting the sandbox image {SANDBOX} (about 50 MB)", flush=True)
            docker = subprocess.run(["docker", "pull", "-q", SANDBOX], capture_output=True).returncode == 0
    marks = {}
    for _ in range(a.rounds):
        for name, q, check in TASKS + (CODE if docker else []):
            t0 = time.time()
            try:
                answer = ask(a, q, 1200, a.think)["text"]
            except U.HTTPError as e:
                answer = ""; print("  ", refused(e), flush=True)
            try:
                ok = sandbox(code(answer) + "\n\n" + check + "\nprint('ALL-PASSED')\n") if isinstance(check, str) else bool(check(answer))
            except (ValueError, TypeError, AttributeError):
                ok = False                                      # an answer in the wrong shape is a wrong answer
            marks.setdefault(name, []).append(ok)
            print(f"  {'pass' if ok else 'FAIL'}  {name}  ({time.time() - t0:.1f} s)", flush=True)
    if not docker:
        print("Code tasks skipped: Docker is not available, and model-written code is never run directly on your computer.")

    rec = {"ts": int(time.time()), "label": a.label, "think": a.think, "write_tps": round(tps, 1), "read_tps": round(read) if read else None,
           "watts": round(watts) if watts else None, "kwh_per_million": round(kwh, 2) if kwh else None,
           "passed": sum(sum(v) for v in marks.values()), "tasks": sum(len(v) for v in marks.values()), "marks": marks}
    print(json.dumps(rec))
    if not a.no_save:
        os.makedirs(HOME, exist_ok=True)
        with open(os.path.join(HOME, "results.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as e:
        sys.exit(f"Benchmark stopped: {e}")
