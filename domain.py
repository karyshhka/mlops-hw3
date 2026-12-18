"""Доступен только внутри сети Docker."""

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from common import *

app = FastAPI()


@app.get("/")
def health():
    with db() as c:
        c.execute("select 1")
    return "ok"


@app.post("/{name}")
def call(name: str, args: dict, request: Request):
    if request.headers.get("x-admin") != admin:
        raise HTTPException(403)
    u = auth(request)
    ns, fault = sandbox(request)
    try:
        a = validate(name, args)
    except ValueError:
        raise HTTPException(422)
    person = people[u]
    org = person["tenant_id"]
    account = next(x for x in fixture["accounts"] if x["tenant_id"] == org)
    if name == "get_account":
        return account
    if name == "get_service_status":
        return next(
            x
            for x in fixture["service_statuses"]
            if x["region"] == account["region"] and x["service_id"] == a["service_id"]
        )
    with db() as c:
        if name == "get_ticket":
            row = c.execute(
                "select payload from tickets where ns=%s and tid=%s",
                (ns, a["ticket_id"]),
            ).fetchone()
            if row:
                t = row["payload"]
                if t["tenant_id"] == org and (
                    t["user_id"] == u or person["role"] == "operator"
                ):
                    return t
            raise HTTPException(404)
        if name != "create_ticket":
            raise HTTPException(400)
        pid = a.pop("pid")
        t = dict(
            a, user_id=u, tenant_id=org, ticket_id="T" + pid.upper(), status="open"
        )
        new = c.execute(
            "insert into tickets values(%s,%s,%s,%s) on conflict do nothing returning tid",
            (ns, t["ticket_id"], pid, Jsonb(t)),
        ).fetchone()
        if (
            not new
            and c.execute(
                "select payload from tickets where ns=%s and pid=%s", (ns, pid)
            ).fetchone()["payload"]
            != t
        ):
            raise HTTPException(409)
    if new and fault == "lost_write_response_once":

        def broken():
            raise ConnectionResetError("test after commit")
            yield b""

        return StreamingResponse(broken())
    return t
