.PHONY: setup check test lint fmt typecheck arch db-upgrade

BACKEND := backend

setup:
	cd $(BACKEND) && uv sync --python 3.12
	cd $(BACKEND) && uv run pre-commit install --config ../.pre-commit-config.yaml

fmt:
	cd $(BACKEND) && uv run ruff format . && uv run ruff check --fix .

lint:
	cd $(BACKEND) && uv run ruff format --check . && uv run ruff check .

typecheck:
	cd $(BACKEND) && uv run mypy

arch:
	cd $(BACKEND) && uv run lint-imports

test:
	cd $(BACKEND) && uv run pytest

check: lint typecheck arch test

db-upgrade:
	cd $(BACKEND) && uv run swing-edge db upgrade
