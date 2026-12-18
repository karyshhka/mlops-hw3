"""Сохранить независимую проверку оценок для приложенной пары прогонов."""

import csv
import sys
import re
from pathlib import Path


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


root = Path(__file__).resolve().parents[1]
folder = root / "reports"
source = (
    Path(sys.argv[1]).expanduser()
    if len(sys.argv) > 1
    else Path.home() / "Downloads" / "mac-review.csv"
)
if not source.is_file():
    sys.exit("Файл не найден. Укажите его путь после python3 tools/save_review.py")
original = {r["ns"]: r for r in read(folder / "review.csv")}
rows = read(source)
if len(rows) != 144 or {r["ns"] for r in rows} != set(original):
    sys.exit("Ожидается CSV из reports/check.html для 144 попыток этого эксперимента.")
audit = []
changes = 0
for r in rows:
    a = original[r["ns"]]
    if any(a[k] != r[k] for k in ("config", "case", "attempt")):
        sys.exit("Проверьте соответствие строк исходной разметке.")
    if r.get("human") != "yes":
        continue
    for field in ("facts", "support"):
        if r[field] not in ("0", "1"):
            sys.exit("Для проверенных строк нужны обе оценки, 0 или 1.")
    diff = any(r[k] != a[k] for k in ("facts", "support"))
    if not r["reason"].strip() or (diff and r["reason"].strip() == a["reason"].strip()):
        sys.exit(
            f"Поясните свою оценку в {r['case']} {r['config']} (попытка {r['attempt']}) и скачайте CSV ещё раз."
        )
    changes += int(diff)
    audit.append(
        [
            r["case"],
            r["config"],
            r["attempt"],
            a["facts"],
            r["facts"],
            a["support"],
            r["support"],
            r["reason"],
            r["ns"],
        ]
    )
if len(audit) < 12:
    sys.exit(
        f"Отмечено {len(audit)}. Лично проверьте минимум 12 оценок, включая спорные случаи."
    )


def cell(v):
    return (
        " ".join(v.split())
        .replace("|", "&#124;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


content = [
    "# Личная проверка смысловых оценок",
    "",
    f"Проверено {len(audit)} из 144 попыток. Расхождений с исходными баллами — {changes}. В таблице отчёта сохранены исходные оценки ИИ, здесь приведена независимая проверка.",
    "",
    "| Сценарий | Версия | Повтор | Факты ИИ | Факты автора | Опора ИИ | Опора автора | Основание | Пространство |",
    "|---|---|---:|---:|---:|---:|---:|---|---|",
]
content.extend("| " + " | ".join(map(cell, r)) + " |" for r in audit)
report = folder / "REPORT.md"
line = f"**Личная сверка** — проверено {len(audit)} из 144 оценок, расхождений по баллам — {changes}. [Сверка и основания](HUMAN_REVIEW.md). Основные метрики рассчитаны по исходной разметке ИИ."
text, count = re.subn(
    r"\*\*Личная сверка.*?(?= Набор открыт)", line, report.read_text(encoding="utf8")
)
if count != 1:
    sys.exit("Не найдена строка для итогов сверки в отчёте.")
(folder / "HUMAN_REVIEW.md").write_text("\n".join(content) + "\n", encoding="utf8")
report.write_text(text, encoding="utf8")
print(
    f"Сохранено оценок — {len(audit)}, расхождений — {changes}. Проверьте reports/HUMAN_REVIEW.md и раздел 4 отчёта."
)
