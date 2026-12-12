# Swing Edge

Personal decision-support system for NSE swing trades (2–15 day holds). It produces a daily ranked list of setups with entry, stop, target, quantity and a reason. Every order is placed by hand.

Not financial advice.

- Spec: `AI Swing Trading Helper Professional Build Plan.md`
- Build steps and progress: `docs/BUILD_STEPS.md`
- Architecture: `docs/ARCHITECTURE.md`
- Rules for Claude: `CLAUDE.md`

## Quick start

```bash
brew install uv          # once
cp .env.example .env
make setup
make check
```
