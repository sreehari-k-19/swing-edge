# ADR 0001: Clean (hexagonal) architecture in one Python app

Date: 2026-12-12 · Status: Accepted

## Context
One person builds and runs the system. The plan grows later into a Go gateway and a live service. Trading rules must be unit-tested, and the backtest and live run must share them.

## Decision
One Python package with four layers: domain, application, infrastructure and entrypoints. Arrows point inward only. Ports are `typing.Protocol`. `import-linter` enforces the layers in CI.

## Consequences
- Domain rules are pure and fast to test, and the backtest reuses them.
- Swapping SQLite for Postgres, or NSE for another source, touches only infrastructure.
- Splitting into services later means putting an API on top of a use case. No rewrite.
- Cost: a few more files than a flat script layout.
