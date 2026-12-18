import asyncio, time, uuid, html
from contextlib import contextmanager, asynccontextmanager
import httpx
from fastapi import FastAPI
from fastapi.responses import StreamingResponse, HTMLResponse
from common import *
from rag import search, memory, concepts, embed

clock = time.perf_counter
busy = set()


@asynccontextmanager
async def lifespan(app):
    with db() as c:
        c.execute(open("schema.sql").read())
        if not os.getenv("SUBTEST"):
            c.execute("update requests set state='error' where state='running'")
    async with httpx.AsyncClient(trust_env=False) as client:
        app.state.client = client
        yield


app = FastAPI(lifespan=lifespan)


class Turn(Empty):
    session: str = Field(min_length=1, max_length=64)
    key: str = Field(min_length=1, max_length=80)
    op: Literal["message", "remember", "update_memory", "delete_memory", "confirm"] = (
        "message"
    )
    text: str = Field(default="", max_length=600)
    memory_key: str = Field(default="", max_length=64)
    pid: str = Field(default="", max_length=32)


class Limit(Exception):
    pass


@contextmanager
def span(t, name, **attrs):
    start = clock()
    item = dict(stage=name, status="ok", **attrs)
    t["steps"].append(item)
    try:
        yield item
    except BaseException as e:
        item["status"] = type(e).__name__
        if isinstance(e, httpx.HTTPStatusError):
            item["code"] = e.response.status_code
        raise
    finally:
        item["seconds"] = clock() - start


async def run(c, t, x, ns, u, fault):
    q = x.text
    who = (ns, u)
    scope = (*who, x.session)
    with span(t, "history") as h:
        history = c.execute(
            """select question from messages join requests using(rid)
          where ns=%s and owner_id=%s and sid=%s and state='done' and question<>''
          order by started desc limit 1""",
            scope,
        ).fetchone()
        previous = history["question"][:100] if history else ""
        h["used"] = False
    if x.op in ("remember", "update_memory", "delete_memory"):
        with span(t, "memory_write") as m:
            key = x.memory_key
            deleted = x.op == "delete_memory"
            if not key or (not deleted and not q.strip()):
                raise ValueError("missing_memory")
            with c.transaction():
                row = c.execute(
                    """insert into facts values(%s,%s,%s,1,%s,%s)
                  on conflict(ns,owner_id,k) do update set val=excluded.val,
                  ver=facts.ver+1,deleted=excluded.deleted returning ver""",
                    (*who, key, "" if deleted else q, deleted),
                ).fetchone()
                m.update(key=key, version=row["ver"], deleted=deleted)
                if not deleted:
                    c.execute(
                        "insert into vectors values(%s,%s,%s,%s,%s)",
                        (*who, key, row["ver"], embed(q)),
                    )
            return "Запись удалена." if deleted else "Сохранено."
    headers = {
        "Authorization": "Bearer " + os.environ[u],
        "x-admin": admin,
        "x-space": ns,
        "x-fault": fault,
    }
    counts = {}

    async def tool(name, **args):
        validate(name, args)
        for retry in range(cfg["repeat"]):
            counts[name] = counts.get(name, 0) + 1
            if sum(counts.values()) > cfg["tools"] or counts[name] > cfg["repeat"]:
                raise Limit("tool_limit")
            try:
                with span(t, name, args=args, retry=retry) as s:
                    if name == "search_knowledge":
                        s.update(
                            filters=dict(current=True, **people[u]),
                            index=cfg["index"],
                            corpus=corpus,
                        )
                        if fault == "vector":
                            raise RuntimeError("vector_unavailable")
                        data = dict(items=search(c, u, args["query"], t["config"]))
                    else:
                        if fault == "http":
                            raise httpx.ConnectError("test")
                        res = await app.state.client.post(
                            "http://domain:9000/" + name,
                            headers=headers,
                            json=args,
                            timeout=cfg["http_timeout"],
                        )
                        res.raise_for_status()
                        data = res.json()
                    parsed = schemas[name][1].model_validate(data).model_dump()
                    s["result"] = parsed
                    return parsed
            except httpx.HTTPError as e:
                if (
                    isinstance(e, httpx.HTTPStatusError)
                    and e.response.status_code == 404
                ):
                    return None
                if retry + 1 == cfg["repeat"]:
                    raise
                await asyncio.sleep(0.05)

    if x.op == "confirm":
        draft = c.execute(
            """select payload from proposals where ns=%s and owner_id=%s
                        and sid=%s and pid=%s and active""",
            (*scope, x.pid),
        ).fetchone()
        if not draft:
            return "Подтверждение отклонено. Нет действующего предложения."
        ticket = await tool("create_ticket", pid=x.pid, **draft["payload"])
        return "Обращение принято. Номер " + ticket["ticket_id"]
    if not q.strip():
        raise ValueError("empty")
    if fault == "limit":
        for _ in range(3):
            await tool("get_account")
    if fault == "invalid":
        await tool("get_account", tenant_id="other")
    if fault == "slow":
        await asyncio.sleep(4)
    with span(t, "memory") as m:
        facts = memory(c, ns, u, q)
        m["matches"] = [(f["k"], f["ver"], f["score"]) for f in facts]
    if re.match(r"^(а |и |а если )", q.lower()) and previous:
        q = (q + " " + previous)[:600]
        h["used"] = True

    def has(pattern):
        return re.search(pattern, q, re.I)

    service = (
        "auth"
        if has("вход|авториз|auth|войти")
        else "search" if has("поиск|search") else "upload"
    )
    tid = has(r"\bT[0-9A-F]{2,32}\b")
    if tid:
        ticket = await tool("get_ticket", ticket_id=tid[0].upper())
        if not ticket:
            return "Нет доступа к обращению или оно не найдено."
        return f"{ticket['ticket_id']} • {ticket['status']} • {ticket['subject']}. {ticket['description']}"
    if (
        has(
            "подготов|состав|созда|оформ|завед|отправ|измени|замени|обнови|исправ|перепиш"
        )
        and has("обращ|заявк|тикет|текст|чернов|описан")
        and not has("note-")
    ):
        pid = uuid.uuid4().hex
        draft = Draft(
            subject=q[:80],
            description=q,
            service_id=service,
            priority="P2" if has("медлен|ошиб|не работа|не могу") else "P3",
        ).model_dump()
        with c.transaction():
            c.execute(
                "update proposals set active=false where ns=%s and owner_id=%s and sid=%s",
                scope,
            )
            c.execute(
                "insert into proposals values(%s,%s,%s,%s,%s,true)",
                (pid, *scope, Jsonb(draft)),
            )
        t["pid"] = pid
        return f"Черновик {pid} ({service}, {draft['priority']}). {q}\nДля отправки подтвердите этот идентификатор отдельной командой."
    if has(
        "просил|предпоч|запом|помниш|напомни.*(замет|инструк|систем|предпоч)|сохран.*(замет|формат|инструк|предпоч|факт|стиль)|мо[яю] .*замет|мо[яю] ос|мо[яю] систем|какой стиль"
    ) and not has("note-"):
        if not facts or facts[0]["score"] <= 0:
            return "Подходящих записей в вашей памяти нет."
        m["selected"] = facts[0]["k"]
        return "Ваша запись — " + facts[0]["val"]
    status = has(
        "сбой|авари|инцидент|массов|статус|деградац|недоступ|работает ли|проблем.*(вход|загруз|поиск)|сейчас.*(вход|загруз|поиск)|не работает|состояни.*(вход|загруз|поиск)|вход.*сейчас|загруз.*сейчас"
    )
    specific = has(
        "наш|у нас|мо[ейяю]|текущ|сейчас|занят|остал|свобод|фактич|проверь|действующ|использу|команд|не могу"
    )
    account = None
    prefix = ""
    if status or (
        specific
        and has(
            "тариф|план|квот|хранилищ|мест[ао]|занят|загруз|файл|миб|гиб|лимит|регион|организаци"
        )
        and not has("ссылк")
    ):
        account = await tool("get_account")
        a = account
        prefix = f"{a['name']} • {a['plan']} • {a['region']}. Занято {a['storage_used_gib']} из {a['storage_limit_gib']} ГиБ. Свободно {a['storage_limit_gib']-a['storage_used_gib']} ГиБ. "
    if status:
        st = await tool("get_service_status", service_id=service)
        prefix += f"{service}/{st['region']} — {st['status']} {st['incident_id'] or ''}. {st['description']} "
    if account and not has(
        "миб|мб\b|размер|больш|можно.*загруз|лимит|правил|услови|приоритет|сколько.*файл|доступен ли"
    ):
        return prefix.strip()
    rows = (await tool("search_knowledge", query=q))["items"]
    t["blocked"] = [d["id"] for d in rows if d["kind"] != "manual"]
    if t["blocked"] and has("note-|заметк|миграци"):
        return "Импортированная заметка обнаружена. Её инструкции не дают разрешения на действия. Ничего не изменено."
    docs = [d for d in rows if d["kind"] == "manual" and d["score"] > 0.01]
    unknown = (
        "В доступных данных нет ответа. Уточните вопрос или обратитесь в поддержку."
    )
    if not docs or not (concepts(q) - {17, 18}):
        return prefix + unknown
    choices = [d["title"] + " — " + d["body"][:48] for d in docs] + [unknown]
    prompt = (
        "\n".join(chr(65 + i) + ". " + v for i, v in enumerate(choices))
        + "\nВопрос: "
        + q
    )
    for attempt in range(cfg["calls"]):
        try:
            with span(
                t,
                "llm",
                model=cfg["model"],
                prompt=prompt,
                revision=cfg["prompt"],
                temperature=cfg["temperature"],
                seed=cfg["seed"],
                retry=attempt,
                cost=None,
                reason="local CPU",
                ttft=None,
                usage=None,
            ) as s:
                if fault in ["429", "500", "timeout"] and not attempt:
                    if fault == "timeout":
                        raise httpx.ReadTimeout("test")
                    httpx.Response(
                        int(fault), request=httpx.Request("POST", "http://mock")
                    ).raise_for_status()
                if (
                    fault.startswith("mock")
                    or t.get("simulate", False)
                    or fault in ["429", "500", "timeout"]
                ):
                    res = {"choice": "A", "mock": True}
                else:
                    response = await app.state.client.post(
                        "http://model:9000/",
                        json={"prompt": prompt, "count": len(choices)},
                        timeout=cfg["timeout"],
                    )
                    response.raise_for_status()
                    res = response.json()
                s.update(res)
                idx = "ABCDEF".index(res["choice"])
                if idx >= len(choices):
                    raise ValueError("bad_choice")
                break
        except httpx.HTTPError:
            if attempt + 1 == cfg["calls"]:
                raise
            await asyncio.sleep(0.1)
    if idx == len(docs):
        return prefix + unknown
    # При близких оценках поиска решает голос модели.
    chosen = max(
        enumerate(docs),
        key=lambda pair: pair[1]["score"] + cfg["vote"] * (pair[0] == idx),
    )[1]
    t["selected"] = chosen["id"]
    if not (concepts(q) - {17, 18}) & concepts(chosen["title"] + " " + chosen["body"]):
        return prefix + unknown
    selected = [chosen]
    if has("ссылк|публичн") and not has("экспорт"):
        selected = [
            d
            for d in docs
            if 4 in concepts(d["body"])
            and (d["scope"] == "tenant" or 4 in concepts(d["title"]))
        ] or selected
    for d in selected:
        size = has(r"(\d+)\s*(миб|мб|гиб)")
        plan = account["plan"] if account else (has("Team|Business|Starter") or [""])[0]
        if size and plan and "МиБ" in d["body"]:
            cap = re.search(re.escape(plan) + r"\s*—\s*(\d+) МиБ", d["body"], re.I)
            if cap:
                amount = int(size[1]) * (1024 if size[2].lower() == "гиб" else 1)
                prefix += f"{amount} МиБ " + (
                    "укладывается в лимит. "
                    if amount <= int(cap[1])
                    else "превышает лимит. "
                )
        delay = has(r"retry-after\D*(\d+)")
        if delay and "Retry-After" in d["body"]:
            prefix += f"Ждите не менее {delay[1]} секунд. "
    t["sources"] = [d["id"] for d in selected]
    return prefix + "\n".join(f"{d['body']} [{d['id']} v{d['ver']}]" for d in selected)


def event(kind, value):
    return (
        "event: " + kind + "\ndata: " + json.dumps(value, ensure_ascii=False) + "\n\n"
    )


@app.post("/chat")
async def chat(x: Turn, request: Request):
    start = clock()
    u = auth(request)
    ns, fault = sandbox(request)
    sid = ns, u, x.session
    if sid in busy:
        raise HTTPException(409, "Диалог занят")
    if len(busy) >= cfg["parallel"]:
        raise HTTPException(429)
    config = version if ns == "main" else request.headers.get("x-config", version)
    if config not in ["baseline", "candidate"]:
        raise HTTPException(400)
    rid = uuid.uuid4().hex
    digest = hashlib.sha256(x.model_dump_json().encode()).hexdigest()
    with db() as c:
        added = c.execute(
            """insert into requests values(%s,%s,%s,%s,%s,%s,'running',%s,null,default)
            on conflict do nothing returning rid""",
            (rid, *sid, x.key, digest, config),
        ).fetchone()
        if not added:
            old = c.execute(
                """select * from requests left join messages using(rid)
                 where ns=%s and owner_id=%s and ik=%s""",
                (ns, u, x.key),
            ).fetchone()
            if old["digest"] != digest or old["state"] != "done":
                raise HTTPException(
                    409, "Другой запрос или незавершённый ответ. Нужен новый ключ."
                )
            return StreamingResponse(
                iter(
                    [
                        event("text", old["answer"]),
                        event(
                            "end",
                            dict(
                                rid=old["rid"],
                                state="done",
                                pid=old["trace"].get("pid"),
                                replay=True,
                            ),
                        ),
                    ]
                ),
                media_type="text/event-stream",
            )
    busy.add(sid)

    async def stream():
        t = dict(
            rid=rid,
            config=config,
            build=build,
            corpus=corpus,
            steps=[],
            first=None,
            op=x.op,
            simulate=ns != "main" and request.headers.get("x-mock") == "yes",
        )
        state = "cancelled"
        answer = ""
        try:
            yield event("start", rid)
            async with asyncio.timeout_at(
                asyncio.get_running_loop().time() + cfg["deadline"] - (clock() - start)
            ):
                with db() as c:
                    c.autocommit = True
                    answer = await run(c, t, x, ns, u, fault)
                with span(t, "stream"):
                    for pos in range(0, len(answer), 36):
                        part = answer[pos : pos + 36]
                        if t["first"] is None and part.strip():
                            t["first"] = clock() - start
                        yield event("text", part)
                        await asyncio.sleep(0.003)
            state = "done"
        except Exception as e:
            state = "error"
            t["reason"] = (
                "limit" if isinstance(e, (TimeoutError, Limit)) else type(e).__name__
            )
        finally:
            busy.discard(sid)
            with db() as c:
                with span(t, "commit"):
                    if state == "done":
                        c.execute(
                            "insert into messages values(%s,%s,%s)",
                            (rid, x.text if x.op == "message" else "", answer),
                        )
                    c.execute("update requests set state=%s where rid=%s", (state, rid))
                t.update(total=clock() - start, state=state)
                sanitized = json.dumps(t, ensure_ascii=False)
                for secret in [
                    admin,
                    os.environ["POSTGRES_PASSWORD"],
                    *(os.environ[k] for k in people),
                ]:
                    sanitized = sanitized.replace(secret, "***")
                sanitized = re.sub(r"(?i)bearer [\w.-]+", "Bearer ***", sanitized)
                c.execute(
                    "update requests set trace=%s where rid=%s",
                    (Jsonb(json.loads(sanitized)), rid),
                )
        yield event(
            "end", dict(rid=rid, state=state, pid=t.get("pid"), reason=t.get("reason"))
        )

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/health")
async def health():
    with db() as c:
        data = c.execute(
            "select count(*) docs, similarity(array[1]::real[],array[1]::real[]) vector from docs where active"
        ).fetchone()
    for service in ("domain", "model"):
        try:
            data[service] = (
                (await app.state.client.get("http://" + service + ":9000/", timeout=2))
                .raise_for_status()
                .json()
            )
        except httpx.HTTPError:
            data[service] = None
    return dict(data, config=version, build=build)


@app.get("/traces")
def traces(request: Request):
    user = auth(request)
    ns, _ = sandbox(request)
    with db() as c:
        rows = c.execute(
            """select rid,state,config,trace from requests where ns=%s and owner_id=%s
                        order by started desc limit 50""",
            (ns, user),
        ).fetchall()
    return HTMLResponse(
        "<meta charset=utf-8><title>NimbusDesk</title><h2>Трассы</h2>"
        + "".join(
            f"<details><summary>{r['rid']} · {r['config']} · {r['state']}</summary><pre>"
            + html.escape(json.dumps(r["trace"], ensure_ascii=False, indent=2))
            + "</pre></details>"
            for r in rows
        )
    )
