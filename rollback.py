"""Запускается с хоста. До и после переключения проверяет один и тот же диалог."""

import subprocess, json, uuid


def exe(*cmd):
    return subprocess.check_output(
        ["docker", "compose", "exec", "-T", "agent", *cmd], text=True
    ).strip()


sid = uuid.uuid4().hex
key = uuid.uuid4().hex
for v in ("baseline", "candidate", "baseline"):
    subprocess.run(["make", "switch", "CONFIG=" + v], check=True)
    arg = ["python", "cli.py", "--session", sid]
    print(exe(*arg, "--key", key, "Какой у нас тариф?"))
    print(exe(*arg, "Покажи T100"))
    sql = """from common import *
with db() as c:
 print(json.dumps(c.execute("select rid,config,state from requests join messages using(rid) where sid=%s order by started",('%s',)).fetchall()))""".replace(
        "('%s',)", repr((sid,))
    )
    rows = json.loads(exe("python", "-c", sql))
    assert rows[-1]["config"] == v and rows[0]["config"] == "baseline"
    if len(rows) == 2:
        original = rows[0]["rid"]
    assert original == rows[0]["rid"]
    print(rows)
assert [r["config"] for r in rows] == ["baseline", "baseline", "candidate", "baseline"]
