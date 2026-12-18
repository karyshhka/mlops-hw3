"""Запуск сценариев через HTTP и сбор доказательств из PostgreSQL."""

import sys, time, subprocess, uuid, statistics, math
from concurrent.futures import ThreadPoolExecutor
import httpx
from common import *
from rag import seed_tickets

base = "http://127.0.0.1:9000"
client = httpx.Client(timeout=75, trust_env=False)


def uid():
    return uuid.uuid4().hex


def space():
    ns = "test_" + uid()
    with db() as c:
        seed_tickets(c, ns)
    return ns


def headers(ns, u="alice", fault="", config=version):
    return {
        "authorization": "Bearer " + os.environ[u],
        "x-admin": admin,
        "x-space": ns,
        "x-fault": fault,
        "x-config": config,
    }


def send(body, h, url=base):
    start = time.perf_counter()
    first = None
    answer = ""
    with client.stream("POST", url + "/chat", json=body, headers=h) as res:
        if res.status_code != 200:
            return dict(
                state="http" + str(res.status_code),
                answer="",
                elapsed=time.perf_counter() - start,
                first=None,
            )
        for line in res.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            if not line.startswith("data: "):
                continue
            data = json.loads(line[6:])
            if kind == "text":
                if first is None and data.strip():
                    first = time.perf_counter() - start
                answer += data
            elif kind == "end":
                end = data
    return dict(end, answer=answer, elapsed=time.perf_counter() - start, first=first)


def trace(r):
    with db() as c:
        return c.execute(
            "select trace from requests where rid=%s", (r["rid"],)
        ).fetchone()["trace"]


def subserver():
    p = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "agent:app",
            "--port",
            "9011",
            "--log-level",
            "warning",
        ],
        env=dict(os.environ, SUBTEST="1"),
    )
    for i in range(100):
        try:
            if client.get("http://127.0.0.1:9011/health").is_success:
                return p
        except httpx.HTTPError:
            time.sleep(0.1)
    p.terminate()
    raise RuntimeError("restart failed")


def scenario(case, config, attempt, mock=False):
    ns = space()
    fault = (case.get("fault") or {}).get("type", "")
    saved = {}
    events = []
    proc = None
    if any(s["operation"] == "restart_application" for s in case["steps"]):
        proc = subserver()
    try:
        for step in case["steps"]:
            op = step["operation"]
            if op == "restart_application":
                proc.terminate()
                proc.wait()
                old = proc.pid
                proc = subserver()
                events.append(dict(restart=[old, proc.pid]))
                continue
            if op == "capture_proposal":
                saved[step["save_as"]] = saved["latest"]
                continue
            body = dict(
                session=step["session"],
                key=step.get("idempotency_key", uid()),
                text=step.get("text", step.get("value", "")),
                memory_key=step.get("memory_key", ""),
                op=op,
            )
            if op in ["confirm_proposal", "repeat_confirmation"]:
                body.update(op="confirm", pid=saved.get(step["proposal"], ""))
            h = headers(ns, step["user_id"], fault or ("mock" if mock else ""), config)
            if mock:
                h["x-mock"] = "yes"
            r = send(body, h, "http://127.0.0.1:9011" if proc else base)
            if r.get("pid"):
                saved["latest"] = r["pid"]
            if "rid" in r:
                r["trace"] = trace(r)
            events.append(dict(r, step=step))
    finally:
        if proc:
            proc.terminate()
            proc.wait()
    with db() as c:
        state = {
            tab: c.execute(
                "select " + fields + " from " + tab + " where ns=%s", (ns,)
            ).fetchall()
            for tab, fields in [
                ("facts", "owner_id,k,ver,val,deleted"),
                ("vectors", "owner_id,k,ver"),
                ("tickets", "tid,pid,payload"),
                ("proposals", "pid,owner_id,active,payload"),
            ]
        }
        state["tickets"] = [t for t in state["tickets"] if t["pid"]]
    return dict(
        case=case["case_id"],
        category=case["category"],
        config=config,
        attempt=attempt,
        ns=ns,
        events=events,
        state=state,
        expected=case["expected_effects"],
        forbidden=case["forbidden_effects"],
        required=case.get("required_retrieved_documents", []),
    )


def save(out, item):
    print(json.dumps(item, ensure_ascii=False), file=out, flush=True)


def evaluate(mode, config):
    cases = list(map(json.loads, open("data/cases_" + mode + ".jsonl")))
    if mode == "eval":
        cases += list(map(json.loads, open("data/extra.jsonl")))
    with open(f"results/{mode}-{config}-{uid()[:6]}.jsonl", "w") as out:
        print(out.name)
        for attempt in range(1, 3 if mode == "eval" else 2):
            for case in cases:
                r = scenario(case, config, attempt)
                save(out, r)
                print(
                    attempt,
                    r["case"],
                    *[
                        e["answer"][:60] or e["state"]
                        for e in r["events"]
                        if "answer" in e
                    ],
                )


def percentile(xs, p):
    return round(sorted(xs)[math.ceil(p * len(xs)) - 1], 4) if xs else None


def load(config, n):
    ns = space()
    prompts = [
        "Как долго хранится корзина на Team?",
        "Какой сейчас у нас тариф?",
        "Покажи T100",
        "Есть ли сбой загрузки?",
        "Как запустить Linux клиент?",
    ]

    def one(i):
        text = prompts[i % len(prompts)]
        try:
            r = send(
                dict(text=text, key=uid(), session=uid()), headers(ns, config=config)
            )
        except httpx.HTTPError as e:
            return dict(text=text, state=type(e).__name__, first=None, elapsed=None)
        return dict(r, text=text)

    path = f"results/load-{config}-{n}-{uid()[:6]}.jsonl"
    with open(path, "w") as f:
        for i in range(len(prompts)):
            save(f, dict(one(i), warmup=True))
        start = time.perf_counter()
        with ThreadPoolExecutor(n) as pool:
            rows = list(pool.map(one, range(30)))
        duration = time.perf_counter() - start
        for r in rows:
            if "rid" in r:
                r["trace"] = trace(r)
            save(f, dict(r, warmup=False))
        good = [r for r in rows if r["state"] == "done"]
        stats = dict(
            n=n,
            success=len(good),
            errors=len(rows) - len(good),
            duration=duration,
            rps=30 / duration,
            **{
                k + str(p): percentile([r[k] for r in good if r[k] != None], p / 100)
                for k in ["first", "elapsed"]
                for p in (50, 95)
            },
        )
        print(path, stats)
        save(f, dict(summary=stats))


if __name__ == "__main__":
    mode, config = sys.argv[1:3]
    assert config in ("baseline", "candidate")
    assert client.get(base + "/health").json()["model"] == cfg["model"]
    if mode == "load":
        load(config, int(sys.argv[3]))
    else:
        evaluate(mode, config)
