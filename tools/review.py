"""Создать локальную страницу проверки ответов для текущей пары прогонов."""

import csv, json, glob, os
from pathlib import Path

marks = {
    x["ns"]: x for x in csv.DictReader(open("reports/review.csv", encoding="utf-8-sig"))
}
items = []
for v in ["baseline", "candidate"]:
    path = max(glob.glob("results/eval-" + v + "-*.jsonl"), key=os.path.getmtime)
    for x in map(json.loads, open(path, encoding="utf8")):
        y = marks.get(
            x["ns"],
            dict(
                ns=x["ns"],
                config=v,
                case=x["case"],
                attempt=x["attempt"],
                facts="",
                support="",
                reason="",
            ),
        )
        events = []
        for e in x["events"]:
            if "step" not in e:
                continue
            s = e["step"]
            events.append(
                dict(
                    question=s.get("text", s.get("value", s["operation"])),
                    answer=e["answer"],
                    facts=s.get("required_facts", [])
                    + s.get("expected_sources", [])
                    + s.get("required_tools", []),
                    evidence=[
                        v
                        for v in e["trace"]["steps"]
                        if "result" in v or v.get("status") != "ok"
                    ],
                    tools=[step["stage"] for step in e["trace"]["steps"]],
                )
            )
        items.append(
            dict(
                mark=y,
                events=events,
                expected=x["expected"],
                forbidden=x["forbidden"],
                state=x["state"],
            )
        )
focus = [
    "eval-01",
    "eval-02",
    "eval-03",
    "eval-04",
    "eval-05",
    "eval-10",
    "eval-13",
    "eval-14",
    "eval-17",
    "eval-24",
    "own-09",
    "own-10",
]
items.sort(
    key=lambda i: (
        int(i["mark"]["attempt"]),
        i["mark"]["case"] not in focus,
        i["mark"]["case"],
        i["mark"]["config"],
    )
)
page = Path("tools/review.template").read_text(encoding="utf8")
Path("reports/check.html").write_text(
    page.replace(
        "___DATA___", json.dumps(items, ensure_ascii=False).replace("<", r"\u003c")
    ),
    encoding="utf8",
)
