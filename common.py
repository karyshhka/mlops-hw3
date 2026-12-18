import os, json, hashlib, re
from pathlib import Path
from typing import Literal
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

cfg = json.load(open("config.json"))
fixture = json.load(open("data/service_state.json"))
people = {x["user_id"]: x for x in fixture["identities"]}
admin = os.environ["ADMIN"]
version = os.getenv("CONFIG", "baseline")


def fingerprint(patterns):
    return hashlib.sha256(
        b"".join(
            p.read_bytes() for pat in patterns for p in sorted(Path(".").glob(pat))
        )
    ).hexdigest()[:16]


build = fingerprint(
    [
        "agent.py",
        "common.py",
        "domain.py",
        "rag.py",
        "model.py",
        "schema.sql",
        "config.json",
        "requirements.txt",
    ]
)
corpus = fingerprint(["data/knowledge.jsonl"])


def db():
    return psycopg.connect(
        host="db",
        user="postgres",
        password=os.environ["POSTGRES_PASSWORD"],
        row_factory=dict_row,
        connect_timeout=2,
        options="-c statement_timeout=2500",
    )


def auth(r: Request):
    for u in people:
        if r.headers.get("authorization") == "Bearer " + os.environ[u]:
            return u
    raise HTTPException(401)


def sandbox(r):
    ns = r.headers.get("x-space", "main")
    fault = r.headers.get("x-fault", "")
    if ns != "main" or fault:
        if r.headers.get("x-admin") != admin or not re.fullmatch(
            "test_[a-f0-9]{32}", ns
        ):
            raise HTTPException(403)
    return ns, fault


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Search(Empty):
    query: str = Field(min_length=1, max_length=600)


class Status(Empty):
    service_id: Literal["upload", "auth", "search"]


class TicketID(Empty):
    ticket_id: str = Field(pattern="^T[A-Z0-9]{1,34}$")


class Draft(Status):
    subject: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=600)
    priority: Literal["P1", "P2", "P3"]


class Create(Draft):
    pid: str = Field(pattern="^[a-f0-9]{32}$")


class Ticket(Draft, TicketID):
    user_id: str
    tenant_id: str
    status: str


class Account(Empty):
    plan: str
    tenant_id: str
    name: str
    region: str
    storage_used_gib: int
    storage_limit_gib: int


class Incident(Status):
    region: str
    status: str
    incident_id: str | None
    description: str


class Hit(Empty):
    id: str
    ver: int
    chunk: int
    scope: str
    tenant: str | None
    kind: str
    title: str
    body: str
    score: float


class Hits(Empty):
    items: list[Hit]


schemas = {
    "get_account": (Empty, Account),
    "get_service_status": (Status, Incident),
    "get_ticket": (TicketID, Ticket),
    "create_ticket": (Create, Ticket),
    "search_knowledge": (Search, Hits),
}


def validate(name, args):
    if name not in schemas:
        raise ValueError("unknown_tool")
    return schemas[name][0].model_validate(args).model_dump()
