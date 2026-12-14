# `make dev`: API + dashboard together; Ctrl+C stops both.
.PHONY: dev setup setup-ai check check-ai test lint fmt typecheck arch db-upgrade schedule-install schedule-remove api web-install web-dev web-check web-api-types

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

setup-ai:  # optional AI libraries (torch, transformers): about 1-2 GB
	cd $(BACKEND) && uv sync --group ai

check-ai:  # real-model tests; torch and LightGBM each bring OpenMP, so separate processes
	cd $(BACKEND) && uv run --group ai pytest -m ai --no-cov tests/unit/infrastructure/test_finbert.py
	cd $(BACKEND) && uv run --group ai pytest -m ai --no-cov tests/unit/infrastructure/test_lightgbm_ranker.py

db-upgrade:
	cd $(BACKEND) && uv run swing-edge db upgrade

PLIST := $(HOME)/Library/LaunchAgents/com.swingedge.daily.plist
MORNING_PLIST := $(HOME)/Library/LaunchAgents/com.swingedge.morning.plist
ENTRY_PLIST := $(HOME)/Library/LaunchAgents/com.swingedge.entrycheck.plist

schedule-install:
	mkdir -p data/logs $(HOME)/Library/LaunchAgents
	sed "s|__REPO__|$(CURDIR)|g" scripts/launchd/com.swingedge.daily.plist > $(PLIST)
	sed "s|__REPO__|$(CURDIR)|g" scripts/launchd/com.swingedge.morning.plist > $(MORNING_PLIST)
	sed "s|__REPO__|$(CURDIR)|g" scripts/launchd/com.swingedge.entrycheck.plist > $(ENTRY_PLIST)
	launchctl load $(PLIST)
	launchctl load $(MORNING_PLIST)
	launchctl load $(ENTRY_PLIST)
	@echo "Scheduled: swing-edge daily (weekdays 18:30), morning (08:45) and entry-check (09:20). Logs: data/logs/"

schedule-remove:
	-launchctl unload $(PLIST)
	-launchctl unload $(MORNING_PLIST)
	-launchctl unload $(ENTRY_PLIST)
	rm -f $(PLIST) $(MORNING_PLIST) $(ENTRY_PLIST)

dev:
	$(MAKE) -j2 api web-dev

api:
	cd $(BACKEND) && uv run swing-edge api

web-install:
	cd frontend && pnpm install

web-dev:
	cd frontend && pnpm dev

web-check:
	cd frontend && pnpm check

web-api-types:
	cd frontend && pnpm gen:api
