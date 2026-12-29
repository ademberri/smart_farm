.PHONY: up down logs status setup check format smoke verify-data dev

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=50 simulator spark app

status:
	docker compose ps

setup:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements-dev.txt

check:
	.venv/bin/ruff check api common simulator spark scripts tests
	.venv/bin/ruff format --check api common simulator spark scripts tests
	.venv/bin/pytest -q
	node --check frontend/app.js
	docker compose config --quiet

format:
	.venv/bin/ruff check --fix api common simulator spark scripts tests
	.venv/bin/ruff format api common simulator spark scripts tests

smoke:
	python3 scripts/smoke.py

verify-data:
	python3 scripts/verify_data.py

dev:
	STATE_DIR=runtime WEBHDFS_URL=http://localhost:9870 .venv/bin/uvicorn api.main:app --reload --host 127.0.0.1 --port 8001
