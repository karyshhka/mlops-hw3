from bench import *

for _ in range(35):
    try:
        r = client.get(base + "/health").raise_for_status().json()
        if r["domain"] == "ok" and r["vector"] == 1 and r["model"]:
            print(r)
            break
    except httpx.HTTPError:
        pass
    time.sleep(1)
else:
    print(locals().get("r", "Agent unavailable"))
    sys.exit("Check docker compose logs")
