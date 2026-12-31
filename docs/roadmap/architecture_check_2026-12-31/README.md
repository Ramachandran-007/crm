# Check of the whole architecture, 2026-12-31

**Status: a record of research and decisions. Nothing here is in force, signed or built.** It is kept so that later readers know what was looked at, what was chosen, what was not chosen, and why.

## Why
On 2026-12-31 the owner asked for a check of every layer before the whole flow goes to QA: gestures, a user interface that each customer can shape, parallel work without conflicts, security with traces of attacks and automatic blocking, load, breakdown and restore, performance, behaviour tracking, feedback loops, failure analysis, RAG, fine tuning, evaluation, observability, caching, learning from errors, guardrails, and agents that people can understand. The owner asked that the decisions be taken without questions.

**Who decided.** Every decision below was taken by the orchestrator under the owner's instructions of 2026-12-30 and 2026-12-31. All of them are open to the owner's objection. None of them is the owner's own word, a signature or an approval.

## How
Six agents each read the blueprint, the code of S01 to S04 and the designs of S05 to S10 for one area. No database, load or product test was run for it: the findings come from reading, a few small calculations and web searches. Each file says what was not checked. An independent design reviewer then read all six files and the plan, and found 20 points. The security reviewer read the security points.

| File | Area |
|---|---|
| `A1_INTERFACE.md` | Chat, voice, gestures, free design, ambient use, understandable agents |
| `A2_KNOWLEDGE.md` | RAG, memory, caching of AI answers, fine tuning, the model port |
| `A3_QUALITY_LEARNING.md` | Evaluation, guardrails, feedback, failure analysis, learning |
| `A4_CONCURRENCY_LOAD.md` | Parallel work, load, performance, general caching, building side by side |
| `A5_SECURITY_PUBLIC_PART.md` | Detection, evidence, automatic blocking. **Not complete, on purpose** |
| `A6_RECOVERY_OBSERVABILITY.md` | Breakdown, restore, synchronising, seeing what happens |
| `REVIEW_ARCH.md` | The independent review of all of it |
| `BUILD_PLAN.md` | What counts now: rules, decisions, lanes. Where files disagree, its last section wins |
| `OWNER_SIGNATURES.md` | Draft: what the owner will be asked, at which stage |

## Decisions and why
| Topic | Chosen | Not chosen, and why | What would change it |
|---|---|---|---|
| Gestures | Touch and keyboard for talking, pausing, next | Camera: likely to weaken the page's security policy, and no source found for its rate of false triggers | A measured need, and a way that keeps pictures on the device |
| Free design | Arrangement and theme as data, made of our own blocks; approval, evidence, identity and stop stay ours | Customer code inside our page: it could hide or fake an approval | Own clients through an interface after S09, without the right to approve |
| Approvals | Bind the whole card the person saw, warnings included | Binding only the message text | – |
| RAG | S05's evidence store now; later search inside PostgreSQL, words first | A separate vector database: a second place for customer data. Vectors only if a test set shows a gain | Measured gain on our own Tamil and English questions |
| Fine tuning, semantic cache, answer cache | Not now; a semantic cache never for plans, facts, reviews or replies | Costs, consent, mixing of tenants, stale answers | Five conditions in A2 |
| "Laya" and "Jev" | Not adopted. They are probably two decision models; this was not confirmed | No figures for Tamil found; easy to mislead in published tests | Confirmation of the names, then a trial |
| Learning from errors | The system collects, groups and proposes; a person releases | Changing its own rules: false feedback could steer it | – |
| Guardrails | Enforced by code; a prompt alone does not count | A second model as judge or filter: not now | See A3 |
| Detecting attacks | A closed list of signals, simple rules, evidence as links to existing records | AI that judges behaviour: cannot be tested with a planted fault or explained | An outside test that finds an attack without a signal |
| Automatic blocking | In steps; a hold on a person only on signals that neither a stranger nor an honest mistake can cause; stop, pause and opt-out are never blocked | Locking accounts after failed tries: that is a weapon against honest customers | – |
| Counter-attacks, hidden collection about people | Never | – | – |
| Load | A lane of its own for stop and pause; a fair order between customers | Redis, a connection pooler, partitions, streaming: not now | Named measurements in A4 |
| Restore | S10's scheme stays; open apps, full disk and wrong clock are added | A new scheme | – |
| Alarms | Nine that call somebody, one call per fault, the rest on a list | An alarm for everything | – |
| Provider outage, two releases side by side | Before the first real model, not before the first QA | Now: nothing real is connected | The owner's decision for a provider |
| Building ahead | Pure functions, texts, test data, tools and pages on example data on local branches; merges only in order, after each gate | Building everything at once: rights and sending must wait for the gate before them | – |

## What the first QA of the whole flow will be
Invented data, a mock AI that understands prepared sentences only, and pretend mails that never leave the computer. Free sentences need a real model, which needs a provider, money and the owner's decision.

## What is not here
- The list of all ways in and out with what is missing, and the points found in finished code. They are published with their fixes.
- Measurements of load, search quality or restore time. None has been made yet.
