.PHONY: setup check test lint fmt typecheck arch db-upgrade schedule-install schedule-remove api web-install web-dev web-check web-api-types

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

PLIST := $(HOME)/Library/LaunchAgents/com.swingedge.daily.plist

schedule-install:
	mkdir -p data/logs $(HOME)/Library/LaunchAgents
	sed "s|__REPO__|$(CURDIR)|g" scripts/launchd/com.swingedge.daily.plist > $(PLIST)
	launchctl load $(PLIST)
	@echo "Scheduled: swing-edge daily, weekdays 18:30. Log: data/logs/daily.log"

schedule-remove:
	-launchctl unload $(PLIST)
	rm -f $(PLIST)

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
