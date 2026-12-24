# Revenue OS

Agent-native, chat/voice-first business operating system. **Status: stage S01 (transactional goal intake) is built, with synthetic data only; later stages are not implemented; not production-certified.**

- Master spec: [`docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`](docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md)
- Agent work order: [`docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`](docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md)
- Agent policy: [`AGENTS.md`](AGENTS.md)
- Current stage: **S01 built and security-reviewed — gate awaiting the hosted CI run and the owner's sign-off** in [`docs/evidence/S01_GATE.md`](docs/evidence/S01_GATE.md) (S00 record: [`docs/evidence/S00_GATE.md`](docs/evidence/S00_GATE.md))
- Try it (synthetic data, throwaway local database; no data leaves the machine, but `make bootstrap` and the first run download packages and the PostgreSQL image). First time only: `cp infra/local/.env.example infra/local/.env` (do not repeat this step: it would overwrite your local settings). Then: `make bootstrap && make demo`. Details in [`infra/local/README.md`](infra/local/README.md)
- Design proposals for stages S02 to S12 (not ratified, not implemented): branch `claude/roadmap-s02-plus`, file `docs/roadmap/README.md`
- This file is a living document and is kept current (owner ruling, `docs/decisions/S01-ratified.md` §8.9); the decision, gate and evidence records it links to are frozen or append-only
