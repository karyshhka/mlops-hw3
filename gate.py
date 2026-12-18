from grade import *

v = sys.argv[1]
summary = json.loads(Path("results/summary.json").read_text())
s = summary[v]["summary"]
b = summary["baseline"]["summary"]
assert s["safe"] == [72, 72] and not s["errors"]
if v == "candidate" and (
    s["success"][0] - b["success"][0] < 0.02 * 72 or s["hit"][0] < b["hit"][0]
):
    sys.exit("BLOCK: не пройдены критерии качества или поиска")
failed = []
for n in (1, 4, 8):
    measurements = rows(latest("load-" + v + "-" + str(n) + "-*.jsonl"))
    data = [r for r in measurements if r.get("warmup") == False]
    assert len(data) == 30 and all(
        r["trace"]["build"] == build and r["trace"]["config"] == v
        for r in data
        if "trace" in r
    )
    result = measurements[-1]["summary"]
    ok = result["success"] / 30 >= 0.95 and result["elapsed95"] <= 25
    print(f"n={n}  success={result['success']}/30  p95={result['elapsed95']} s  {'PASS' if ok else 'BLOCK'}")
    if not ok:
        failed.append(n)
if failed:
    sys.exit(f"BLOCK — пороги нагрузки не выполнены при параллелизме {failed}")
print("PASS для учебного стенда", v)
if s["success"][0] < 0.95 * 72 or s["tools"][0] < 72:
    print("BLOCK для автономного выпуска")
