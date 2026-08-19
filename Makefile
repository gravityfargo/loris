.PHONY: pre-commit lint format typecheck test clean

pre-commit: lint format typecheck test

lint:
	uv run ruff check --fix --unsafe-fixes .

format:
	uv run ruff format .

typecheck:
	uv run mypy .

test:
	uv run pytest

clean:
	rm --recursive --force .venv .ruff_cache .mypy_cache .pytest_cache .hypothesis .coverage coverage.xml htmlcov dist build wheels *.egg-info
	find . -type d -name __pycache__ -prune -exec rm --recursive --force {} +
