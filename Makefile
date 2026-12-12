.PHONY: setup check test lint fmt typecheck arch

BACKEND := backend

setup:
	cd $(BACKEND) && uv venv --python 3.12 && uv pip install -e ".[dev]"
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
