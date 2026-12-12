PY := api/.venv/bin/python

.PHONY: setup api web seed samples test reset-demo demo-load
setup:
	python3.11 -m venv api/.venv && api/.venv/bin/pip install -r api/requirements.txt
api:
	cd api && .venv/bin/uvicorn app.main:app --reload --port 8000
web:
	npm --prefix web run dev
seed:
	cd api && .venv/bin/python -m app.seed
samples:
	$(PY) samples/generate.py
test:
	cd api && .venv/bin/pytest -q
# Resets DB + uploads to the seeded starting state; api/cache is kept on purpose (warm demo cache).
# Server up   -> POST /admin/reset-demo (the running process resets itself; safe).
# Server down -> delete the files and reseed. Never deletes the DB under a live server.
API_URL ?= http://127.0.0.1:8000
reset-demo:
	@if curl -fsS -m 2 -o /dev/null $(API_URL)/health 2>/dev/null; then \
	  echo "API is running: resetting in-process"; \
	  curl -fsS -m 60 -X POST $(API_URL)/admin/reset-demo && echo || \
	  { echo "Reset refused (DEMO_MODE=false, an extraction is running, or not a local call). Stop the API or retry."; exit 1; }; \
	else \
	  echo "API is not running: resetting files"; \
	  rm -f api/data/app.db api/data/app.db-* && rm -rf api/data/uploads && $(MAKE) seed; \
	fi
demo-load:
	cd api && .venv/bin/python -m app.demo_load
