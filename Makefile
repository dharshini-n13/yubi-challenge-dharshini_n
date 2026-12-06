# ONE COMMAND (no Docker needed):   make run
# Creates .venv with the exact pinned dependencies, then runs everything end-to-end (~1 min).
PY ?= python3

.PHONY: run test bench docker-run docker-test clean

run: .venv/.installed
	PYTHONPATH=src .venv/bin/python -m bondengine demo
	@echo "Open out/report.html in your browser."

.venv/.installed: requirements.txt requirements-dev.txt
	$(PY) -m venv .venv
	.venv/bin/pip install --quiet -r requirements-dev.txt
	touch .venv/.installed

test: .venv/.installed
	PYTHONPATH=src .venv/bin/python -m pytest

bench: .venv/.installed
	PYTHONPATH=src .venv/bin/python -m bondengine bench --n 100000

# Optional, only if you have Docker:
docker-run:
	docker build -t yubi-bond-engine .
	mkdir -p out
	docker run --rm -v "$(CURDIR)/out:/app/out" yubi-bond-engine

docker-test:
	docker build -t yubi-bond-engine .
	docker run --rm yubi-bond-engine python -m pytest

clean:
	rm -rf out .venv .pytest_cache .hypothesis
