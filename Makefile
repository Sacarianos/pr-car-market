# One source of truth: CI runs `make check`, nothing else.
.PHONY: check format format-check lint typecheck test website secrets audit notebook schedule

check: format-check lint typecheck test website secrets audit
	@echo "make check: all passed"

format:
	uv run ruff format .
	uv run ruff check --fix .

format-check:
	uv run ruff format --check .

lint:
	uv run ruff check .

typecheck:
	uv run pyright

test:
	uv run playwright install chromium
	uv run pytest --cov=car_market --cov-report=term-missing

# The tables of the website's repo, against the copy the upload is tested with.
website:
	./scripts/check-format.sh

secrets:
	gitleaks git --redact --no-banner .

# `make check` uses the network for three things: this public advisory database, the website's
# tables in `website`, and the browser download in `test`, which does nothing once it is installed.
audit:
	uv run pip-audit --skip-editable --progress-spinner off

# Saves the notebook without its results. The repo is public.
notebook:
	@test -f data/market.db || { echo "no data/market.db: run uv run car-market load first"; exit 1; }
	uv run jupyter lab --config=notebooks/jupyter_config.py notebooks/market.ipynb

# Runs the collector by itself about twice a week, with a Windows task.
schedule:
	./scripts/schedule.sh
