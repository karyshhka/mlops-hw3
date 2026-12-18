"""Простой клиент. В контейнере доступны только учебные пользователи."""

import argparse
from bench import *

p = argparse.ArgumentParser()
p.add_argument("text", nargs="?", default="")
p.add_argument("--user", choices=people, default="alice")
p.add_argument("--session", default="one")
p.add_argument("--key", default=uid())
p.add_argument("--remember")
p.add_argument("--update")
p.add_argument("--delete")
p.add_argument("--confirm")
p.add_argument("--traces", action="store_true")
args = p.parse_args()
h = {"authorization": "Bearer " + os.environ[args.user]}
if args.traces:
    path = "results/traces-" + args.user + ".html"
    Path(path).write_text(
        client.get(base + "/traces", headers=h).raise_for_status().text, encoding="utf8"
    )
    print(path)
    sys.exit()
op = (
    "confirm"
    if args.confirm
    else (
        "remember"
        if args.remember
        else (
            "update_memory"
            if args.update
            else "delete_memory" if args.delete else "message"
        )
    )
)
body = dict(
    text=args.text,
    key=args.key,
    session=args.session,
    op=op,
    memory_key=args.remember or args.update or args.delete or "",
    pid=args.confirm or "",
)
with client.stream("POST", base + "/chat", json=body, headers=h) as res:
    if res.status_code != 200:
        sys.exit(res.read().decode())
    for line in res.iter_lines():
        if line.startswith("event: "):
            kind = line[7:]
        if line.startswith("data: "):
            value = json.loads(line[6:])
            if kind == "text":
                print(value, end="", flush=True)
            elif kind == "end":
                print("\n", value)
                if value["state"] != "done":
                    sys.exit(1)
