.PHONY: up up-full down lakehouse lint test

up:
	uv run python ops/bootstrap.py

up-full:
	uv run python ops/bootstrap.py --with-lakehouse

down:
	docker compose -f infra/docker-compose.yml down

lakehouse:
	docker compose -f infra/docker-compose.yml --profile lakehouse run --rm lakehouse

lint:
	uv run ruff check .

test:
	uv run pytest -q
