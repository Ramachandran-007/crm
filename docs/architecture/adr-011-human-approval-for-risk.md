# ADR-011: Human approval for risk, not for routine operation

- **Status:** Accepted (D-66, `docs/decisions/S04-ratified.md`, 2026-12-27). Written 2026-12-25 under D-24 and D-39
- **Date:** 2026-12-25
- **Deciders:** Owner (approver, pending), S02 contract designer (author), Security reviewer
- **Blueprint cross-reference:** §5 ADR-013 (human-in-the-loop for risk, not manual form operation; reversal trigger: policy version and evidence-based relaxation), §1.1, §6.3 steps 6–8, §9.5, §10.3, §11.2 item 4, §11.3, §22 OPEN-08
- **Repo numbering note:** this is **repo ADR-011** and implements **blueprint ADR-013** (D-24, Q-01, Q-113). It is not blueprint ADR-011 (no unrestricted model egress), which is part of repo ADR-005.
- **Relation to other ADRs:** ADR-005 decides how an external effect is authorized. ADR-009 decides whether one may exist. This ADR decides where a human must decide.

## Context

The product is run by stating goals, not by filling in forms. If people must approve every step, they stop reading what they approve. If they approve nothing, a wrong or manipulated model acts alone. The blueprint answers with risk tiers R0 to R4 (§11.3). S02 brings the first human control over a goal after creation: pause, resume and cancel. It has no approvals, no actions and no agents, so this ADR fixes the principle and only the parts that S02 uses.

## Decision

1. **A human decides where the risk tier asks for it, and nowhere else.** R0 and R1 run without approval, inside policy. R2 and R3 need a named human with authority for that exact scope. R4 is always denied; no approval can allow it.
2. **The server sets the tier.** A tier, role or capability sent by a client or produced by a model is ignored or rejected. Missing information rounds the tier up.
3. **Only a human approves.** An agent never decides an approval or changes policy. In S02 an agent sends no goal command (`CAPABILITY_POLICY.md` §4, D); any change needs a new ADR and an owner ruling. A model's text, or "yes" in a chat, is never an approval (blueprint §10.3).
4. **Stopping is easy, starting again is harder.** Pause and cancel reduce authority: one authenticated command from an allowed role, no approval. Resume gives authority back and has stricter rules.
5. **A control that does not exist yet counts as "no".** Where the policy asks for step-up authentication (`A*`) and step-up does not exist, the answer is refused. D-35 applies this to resume by a supervisor.
6. **A goal command is not an approval, and cannot stand in for one.** A goal paused while `awaiting_approval` cannot be resumed in S02 (D-28), so that resuming never looks as if the approval was given.
7. **Every human decision is attributable.** The actor comes from the verified token. The outcome and a reason from a fixed list are recorded, for refusals too (D-32, D-36).

## What S02 builds from this

Only items 3 to 7, for the command route: `docs/architecture/S02_COMMAND_CONTRACT.md` §2 (states), §3 (roles) and §6 (audit). S02 builds no approval request, decision endpoint, step-up, policy engine or approver list. The types in `packages/contracts/src/revenueos_contracts/approvals.py` exist since S00 and stay unused.

## Assumptions

- S02 goals have no external effect (`outbound_enabled` is always false, ADR-009), so pause and resume are internal and reversible (R1), and cancel is final but has no effect outside the system.
- The roles in the token are correct. S02 uses synthetic tokens; real identity arrives at S09.

## Consequences

- An owner can stop work with one command. A supervisor can stop it but not restart it until step-up exists (S09 in `CAPABILITY_POLICY.md` §6).
- In S02 a goal paused while `accepted` can only be cancelled, and `accepted` is the only state the product reaches by itself. An operator who pauses must create a new goal to continue.
- Relaxing a tier later needs a new policy version, evidence and owner acceptance, not a code change alone.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Approve every step | People approve without reading; it is the manual operation the blueprint rejects |
| Approve nothing, rely on model quality | A model is not an authorization boundary (ADR-005) |
| Let the model propose the risk tier | The party being controlled would set its own control |
| Ask for confirmation on pause | Delays the safety control |
| Allow supervisor resume now, add step-up later | Ruled out by D-35 |

## Security implications

The main risks are an approval that is wider than what the human saw, a client or agent that names its own authority, and a second path that has the effect of an approval. Items 2, 3 and 6 close these for S02. The reviewer of a change to these rules is not its implementer.

## Rollback plan

The principle has no rollback; the blueprint allows relaxation only by policy version and evidence. Removing the route keeps the 0.4.0 stored-record handling (fingerprint compared before the stored body is parsed) and event readers that accept the three new types. A plain revert to 0.3.2 is not safe (`S02_COMMAND_CONTRACT.md` §9). Goals stay in the state they have, and records of commands are kept.

## Negative cases that must stay tested

`S02_COMMAND_CONTRACT.md` §10: NEG-17 and NEG-18 (resume after an early pause), NEG-25 and NEG-26 (roles), NEG-29 (a lost role ends replay), NEG-02 (client-supplied authority), NEG-39 (no unrecorded refusal).

## Left open on purpose

- Whether R3 needs one or two approvers beyond D-17, and delegation (OPEN-08; S07).
- Approval lifetime, scope wording, and what the approver must see (S07).
- Step-up factors and freshness (S09).
- Who is an "authorised approver" for a `paused_budget` resume, and how many are needed (S04).
- The policy engine and policy versions (S04).

## Open questions (no IDs assigned here)

1. Is cancel, which cannot be undone, correctly treated as needing no confirmation on the server? Default applied: yes; the client asks for confirmation (`UX_CONTRACT.md` SC-4).
2. Should a supervisor's resume, once step-up exists, need the contract to change or only the policy? Default applied: decide with the step-up design; refused until then.
