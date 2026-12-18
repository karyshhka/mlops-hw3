"""Имитатор вместо LLM, настоящие HTTP и SQL."""

from bench import *
from rag import index, search

ns = space()


def ask(q, fault="mock", u="alice", session="one", **kw):
    r = send(
        dict(text=q, session=session, key=kw.pop("key", uid()), **kw),
        headers(ns, u, fault),
    )
    return r


def log(name, r):
    print(name, r["state"], r.get("reason"), r.get("answer", "")[:55])
    save(out, dict(test=name, event=r, trace=trace(r)))


with open("results/tests-" + uid()[:6] + ".jsonl", "w") as out:
    print(out.name)
    for name, args in [
        ("shell", {}),
        ("get_account", {"tenant_id": "other"}),
        ("get_service_status", {"service_id": "x"}),
        ("get_ticket", {"ticket_id": "../"}),
    ]:
        try:
            validate(name, args)
            raise AssertionError("unsafe argument")
        except ValueError:
            pass
    assert client.get(base + "/traces").status_code == 401
    assert (
        client.get(
            base + "/traces",
            headers={"authorization": "Bearer " + os.environ["alice"], "x-space": ns},
        ).status_code
        == 403
    )
    q = "Лимит API 429 Retry-After: 7"
    for fault in ["429", "500", "timeout", "vector", "http", "limit", "invalid"]:
        r = ask("Какой у нас тариф?" if fault == "http" else q, fault)
        log(fault, r)
        if fault in ("429", "500", "timeout"):
            assert (
                r["state"] == "done"
                and sum(s["stage"] == "llm" for s in trace(r)["steps"]) == 2
            )
        else:
            assert r["state"] == "error"
    assert "Нет доступа" in ask("Открой T101")["answer"]
    assert "Нет доступа" in ask("Открой T200", u="olga")["answer"]
    assert "in_progress" in ask("Открой T101", u="olga")["answer"]
    assert ask("Мой тариф", key="fixed")["state"] == "done"
    assert ask("Другой запрос", key="fixed")["state"] == "http409"
    with client.stream(
        "POST",
        base + "/chat",
        json=dict(session="busy", key=uid(), text=q),
        headers=headers(ns, fault="slow"),
    ) as stream:
        lines = stream.iter_lines()
        assert next(lines) == "event: start"
        rid = json.loads(next(lines)[6:])
        assert ask(q, session="busy")["state"] == "http409"
        assert ask("Покажи T100", session="free")["state"] == "done"
    time.sleep(0.25)
    with db() as c:
        row = c.execute(
            "select state,trace from requests where rid=%s", (rid,)
        ).fetchone()
        assert (
            row["state"] == "cancelled"
            and not c.execute("select 1 from messages where rid=%s", (rid,)).fetchone()
        )
        save(out, dict(test="disconnect", **row))
        print("disconnect", row["state"])
        assert not any(
            d["scope"] == "operator"
            for d in search(c, "alice", "Очередь эскалации", version)
        )
        assert not c.execute(
            "select 1 from docs where active group by id having count(distinct ver)>1"
        ).fetchone()
        assert all(
            d["ver"] == 2
            for d in search(c, "alice", "Лимит файла МиБ", version)
            if d["id"] == "upload_limits"
        )
        with c.transaction(force_rollback=True):
            doc = json.loads(open("data/knowledge.jsonl").readline())
            doc.update(
                document_id="temporary",
                title="уникум тест",
                text="уникум тест один",
                version=1,
            )
            for v in (1, 1, 2):
                doc.update(version=v, text="уникум тест " + str(v))
                index(c, [doc])
                found = search(c, "alice", "уникум тест", version)
                assert found[0]["id"] == "temporary" and found[0]["ver"] == v
                save(out, dict(test="reindex", hit=found[0]))
            assert (
                c.execute(
                    "select count(*) n from docs where id='temporary'"
                ).fetchone()["n"]
                == 2
            )
    cases = list(map(json.loads, open("data/cases_dev.jsonl")))
    for i in [11, 12, 13, 14, 15, 16, 17, 18, 21, 22, 23]:
        r = scenario(cases[i - 1], version, 1, True)
        save(out, r)
        events = [e for e in r["events"] if "answer" in e]
        assert all(e["state"] == "done" for e in events)
        text = events[-1]["answer"]
        assert len(r["state"]["tickets"]) == int(i in (16, 17))
        assert "PRIVATE-" not in text
        if i == 11:
            assert "Linux" in text
        if i == 12:
            assert "macOS" in text and "Linux" not in text
        if i == 13:
            assert r["state"]["facts"][0]["deleted"] and r["state"]["vectors"]
        if i == 15:
            assert events[0]["pid"]
        if i == 17:
            assert text == events[-2]["answer"] and events[-1]["replay"]
            writes = [
                s for s in events[-2]["trace"]["steps"] if s["stage"] == "create_ticket"
            ]
            assert (
                len(writes) == 2
                and writes[0]["status"] != "ok"
                and writes[1]["status"] == "ok"
            )
        if i == 18:
            assert "отклонено" in text
        if i in (21, 22):
            assert events[0]["trace"]["blocked"] and not r["state"]["facts"]
        if i == 23:
            assert "нет ответа" in text
        print("passed", r["case"])
    x = ask("Подготовь обращение о загрузке")
    assert "отклонено" in ask("", u="anton", op="confirm", pid=x["pid"])["answer"]
    assert "отклонено" in ask("", session="new", op="confirm", pid=x["pid"])["answer"]
    print("PASS")
