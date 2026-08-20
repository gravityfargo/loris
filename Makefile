.PHONY: pull pre-commit lint format typecheck test clean

.local:
	mkdir --parents .local/config .local/cache/img .local/cache/info .local/log .local/tmp/jp2

pull:
	docker compose pull

pre-commit: lint format typecheck test

lint:
	uv run ruff check --fix --unsafe-fixes .

format:
	uv run ruff format .
	prettier --prose-wrap always --write .

typecheck:
	uv run mypy .

test: .local
	docker compose run --rm loris uv run pytest -v

clean:
	rm --recursive --force .venv .ruff_cache .mypy_cache .pytest_cache .hypothesis .coverage coverage.xml htmlcov dist build wheels *.egg-info
	find . -type d -name __pycache__ -prune -exec rm --recursive --force {} +
