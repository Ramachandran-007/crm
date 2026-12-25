# Revenue OS

Agent-native, chat/voice-first business operating system. **Status: stage S01 (transactional goal intake) is built and signed off, with synthetic data only; stage S02 (state and events) is built and security-reviewed, but not signed off and not merged into `main`; later stages are not implemented; not production-certified.**

- Master spec: [`docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`](docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md)
- Agent work order: [`docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`](docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md)
- Agent policy: [`AGENTS.md`](AGENTS.md)
- Current stage: **S02 "State and events": pause and cancel commands, an event history, audit records, and a relay that delivers each event and survives crashes. The code is written; the gate evidence and the owner's decision are still to come.** Resuming a goal is refused until S03 (D-45). Owner decisions in [`docs/decisions/S02-ratified.md`](docs/decisions/S02-ratified.md). S01 was approved by the owner on 2026-12-25, with conditions that block merging S02 work (SR-54, SR-63): [`docs/evidence/S01_GATE.md`](docs/evidence/S01_GATE.md) §11 (S00 record: [`docs/evidence/S00_GATE.md`](docs/evidence/S00_GATE.md))
- Try it (synthetic data, throwaway local database; no data leaves the machine, but `make bootstrap` and the first run download packages and the PostgreSQL image). First time only: `cp infra/local/.env.example infra/local/.env` (do not repeat this step: it would overwrite your local settings). Then: `make bootstrap && make demo` for S01 and `make demo-s02` for S02. Details in [`infra/local/README.md`](infra/local/README.md)
- Design proposals for stages S02 to S12 (not implemented; the decisions that blocked the start of S02 are ratified in `docs/decisions/S02-ratified.md`, the rest remain proposals): branch `claude/roadmap-s02-plus`, file `docs/roadmap/README.md`
- This file is a living document and is kept current (owner ruling, `docs/decisions/S01-ratified.md` §8.9); the decision, gate and evidence records it links to are frozen or append-only
