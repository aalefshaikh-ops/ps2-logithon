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
# Resets DB + uploads to the seeded starting state. api/cache is kept on purpose (warm demo cache).
reset-demo:
	rm -f api/data/app.db api/data/app.db-* && rm -rf api/data/uploads && $(MAKE) seed
demo-load:
	cd api && .venv/bin/python -m app.demo_load
