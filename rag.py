"""Небольшой словарь понятий + хеширование основ слов."""

from common import *
import math

groups = [
    r"корзин|удал[её]н|очистк",
    r"версий|версии|верси[яю]|истори",
    r"загруз|размер|миб|мб\b|upload|большой файл",
    r"квот|хранилищ|занято|свободн|мест[ао]",
    r"публичн|ссылк|внешн",
    r"администратор|читател|редактор|рол[ьи]",
    r"экспорт|архив|zip",
    r"429|retry|запрос.*минут|лимит.*api|api.*лимит",
    r"парол|секрет|cvv|диагностик|токен",
    r"единый вход|saml|sso",
    r"linux|линукс|настольн|десктоп",
    r"возврат|верну.*деньг|оплат",
    r"приоритет|p[123]\b|первого ответа",
    r"эскалац|очеред",
    r"смен.*тариф|повысить тариф|понижени",
    r"внутренн.*доступ",
    r"предпоч|просил|инструкц|операционн|\bос\b|формат|linux|macos|windows|стиль|ответ[аы]?\b",
    r"личн|заметк|запом|сохран|памят|private",
    r"авари|инцидент|сбой|деградац",
]


def concepts(s):
    return {i for i, p in enumerate(groups) if re.search(p, s.lower())}


def embed(s):
    v = [0.0] * 512
    for i in concepts(s):
        v[i] = 4.0
    for word in re.findall(r"[\w-]{3,}", s.lower()):
        i = int(hashlib.md5(word[:6].encode()).hexdigest(), 16) % 480
        v[32 + i] = 8.0 if word.startswith("note-") else 1.0
    norm = math.sqrt(sum(x * x for x in v)) or 1
    return [x / norm for x in v]


def index(c, docs):
    for d in docs:
        id, v = d["document_id"], d["version"]
        c.execute("delete from docs where id=%s and ver=%s", (id, v))
        active = d["status"] == "current"
        if active:
            c.execute("update docs set active=false where id=%s and ver<%s", (id, v))
            active = not c.execute(
                "select 1 from docs where id=%s and active and ver>%s", (id, v)
            ).fetchone()
        for start in range(0, len(d["text"]), cfg["chunk"]):
            body = d["text"][start : start + cfg["chunk"]]
            c.execute(
                "insert into docs values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    id,
                    v,
                    start // cfg["chunk"],
                    d["scope"],
                    d["tenant_id"],
                    d["source_kind"],
                    d["title"],
                    body,
                    active,
                    embed(d["title"] + " " + body),
                ),
            )


def search(c, u, q, config):
    p = people[u]
    rows = c.execute(
        """select id,ver,chunk,scope,tenant,kind,title,body,
          similarity(embedding,%s::real[]) score from docs where active and
          (scope='public' or (tenant=%s and (scope='tenant' or
          (scope='operator' and %s='operator')))) order by score desc,id,chunk""",
        (embed(q), p["tenant_id"], p["role"]),
    ).fetchall()
    if cfg[config]:
        for row in rows:
            row["score"] += 0.45 * len(concepts(q) & concepts(row["title"]))
        rows.sort(key=lambda r: -r["score"])
    return rows[: cfg["top_k"]]


def rebuild(c):
    c.execute("delete from vectors")
    for f in c.execute("select * from facts where not deleted").fetchall():
        c.execute(
            "insert into vectors values(%s,%s,%s,%s,%s)",
            (f["ns"], f["owner_id"], f["k"], f["ver"], embed(f["val"])),
        )


def memory(c, ns, u, q):
    return c.execute(
        """select k,ver,val, similarity(embedding,%s::real[]) score
      from vectors join facts using(ns,owner_id,k,ver)
      where ns=%s and owner_id=%s and not deleted order by score desc,k limit 2""",
        (embed(q), ns, u),
    ).fetchall()


def seed_tickets(c, ns):
    for t in fixture["tickets"]:
        c.execute(
            "insert into tickets values(%s,%s,null,%s) on conflict do nothing",
            (ns, t["ticket_id"], Jsonb(t)),
        )


if __name__ == "__main__":
    with db() as c:
        c.execute(open("schema.sql").read())
        index(c, map(json.loads, open("data/knowledge.jsonl")))
        seed_tickets(c, "main")
        rebuild(c)
        print(
            c.execute(
                "select count(*) chunks,count(*) filter(where active) active from docs"
            ).fetchone()
        )
