export COMPOSE_DOCKER_CLI_BUILD=1
export BUILDKIT_PROGRESS=plain

.PHONY: build run test-docker pre-commit lint format typecheck test clean

build:
	mkdir --parents .local/etc .local/cache/img .local/cache/info .local/log .local/www .local/tmp/jp2 .local/images
	docker compose build

run:
	docker compose run --rm loris

test-docker:
	docker compose run --rm loris uv run pytest -v

pre-commit: lint format typecheck test

lint:
	uv run ruff check --fix --unsafe-fixes .

format:
	uv run ruff format .
	prettier --prose-wrap always --write .

typecheck:
	uv run mypy .

test:
	uv run pytest

clean:
	rm --recursive --force .venv .ruff_cache .mypy_cache .pytest_cache .hypothesis .coverage coverage.xml htmlcov dist build wheels *.egg-info
	find . -type d -name __pycache__ -prune -exec rm --recursive --force {} +
