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
	uv run pytest --cov=car_market --cov-report=term-missing

secrets:
	gitleaks git --redact --no-banner .

# The only network call in `make check`: the public advisory database.
audit:
	uv run pip-audit --skip-editable --progress-spinner off
