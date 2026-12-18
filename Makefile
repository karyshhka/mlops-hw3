CONFIG ?= baseline
CONCURRENCY ?= 4
DC = docker compose --profile local
RUN = $(DC) exec -T agent python
.PHONY: up health seed test eval dev load down clean switch check release
up:
	python3 setup.py --local
	docker build -t nimbus:1 .
	CONFIG=$(CONFIG) $(DC) up -d --no-build
	$(MAKE) health
health:
	$(RUN) health.py
seed:
	$(RUN) rag.py
test:
	$(RUN) tools/validate_data.py
	$(RUN) checks.py
eval dev:
	$(RUN) bench.py $@ $(CONFIG)
load:
	$(RUN) bench.py load $(CONFIG) $(CONCURRENCY)
switch:
	@case "$(CONFIG)" in baseline|candidate) ;; *) exit 1 ;; esac
	CONFIG=$(CONFIG) $(DC) up -d --no-build --no-deps agent
	$(MAKE) health
down:
	$(DC) down
clean:
	$(DC) down -v
check: test
	$(RUN) grade.py
release: check
	$(RUN) gate.py $(CONFIG)
demo:
	python3 rollback.py
