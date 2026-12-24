# One source of truth: CI runs `make check`, nothing else.
.PHONY: check format format-check lint typecheck test secrets audit

check: format-check lint typecheck test secrets audit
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

secrets:
	gitleaks git --redact --no-banner .

# `make check` uses the network for two things: this public advisory database, and the browser
# download in `test`, which does nothing once it is installed.
audit:
	uv run pip-audit --skip-editable --progress-spinner off
