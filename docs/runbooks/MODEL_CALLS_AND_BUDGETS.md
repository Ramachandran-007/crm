# Runbook: model calls, budgets and goals that stand still

**For:** the person who runs the local stack. **Applies to:** profiles `local` and `test` (S04). **Design:** `docs/architecture/S04_PLANNER_DESIGN.md`, sections 5, 11 and 12.

In S04 the model is a mock: a small program of our own that pretends to be a model. No AI provider is asked, and no real money is spent (D-62). The programs count the mock's prices as if they were real, so that the limits are proven before the first real provider.

What the monitor reports is in `MONITOR_FINDINGS.md`. This page is about what you see at a goal.

Every command on this page was tried on 2026-12-30 on a throwaway stack.

## 1. Prepare the terminal

Run everything from the top folder of the repository. `make api` must be running in another terminal. Paste this once into each new terminal. It only defines short names and runs nothing:

```bash
ask() {  # ask METHOD PATH [BODY]
  local token key
  token="$(infra/local/run-with-env.sh --stack local .venv/bin/revenueos-dev-token mint --tenant "$TENANT")" || return 1
  key="$(.venv/bin/python -c 'import uuid; print(uuid.uuid4())')"
  curl -sS --noproxy '*' -w '\nHTTP %{http_code}\n' -X "$1" "http://127.0.0.1:8000/v1/goals/$GOAL$2" ${3:+-d "$3"} \
    -H "Content-Type: application/json" -H "Idempotency-Key: $key" -H @<(printf 'Authorization: Bearer %s\n' "$token")
}
goal() { ask GET ""; }
events_of() { ask GET /events; }
command_to() {  # command_to pause|resume|cancel VERSION
  ask POST /commands "{\"command\":\"$1\",\"expected_row_version\":$2,\"reason_code\":\"operator_request\"}"
}
read_only() {  # read_only SQL: as the app role, only rows of this customer, nothing can be changed
  infra/local/run-with-env.sh --stack local --db dev --dsns app .venv/bin/python -I -c '
import os, sys, uuid
import psycopg
tenant, goal, sql = sys.argv[1:]
with psycopg.connect(os.environ["REVENUEOS_APP_DATABASE_URL"]) as c:
    c.read_only = True
    c.execute("SELECT set_config(%s, %s, true)", ("app.tenant_id", str(uuid.UUID(tenant))))
    rows = c.execute(sql, {"goal": goal} if "%(goal)s" in sql else None)
    print(" | ".join(d.name for d in rows.description))
    for row in rows: print(" | ".join(str(v) for v in row))' "$TENANT" "${GOAL:-}" "$1"
}
calls_of() {
  read_only "SELECT r.phase, r.run_no, s.outcome, s.charged_minor AS paise, r.estimate_minor AS reserved
             FROM agent_runs r LEFT JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no)
             WHERE r.goal_id = %(goal)s::uuid ORDER BY r.created_at"
}
windows() {
  read_only "SELECT 'day' AS what, window_start AT TIME ZONE 'UTC' AS begins_utc, used_minor AS paise FROM spend_days
             UNION ALL SELECT 'month', window_start AT TIME ZONE 'UTC', used_minor FROM spend_months ORDER BY 2 DESC LIMIT 6"
}
```

Then say which goal you mean. Both IDs are in every line of the programs that is about a goal:

```bash
TENANT=<tenant_id>
GOAL=<goal_id>
```

| Command | Shows |
|---|---|
| `goal` | The goal: `status` and `row_version` are the two that you need below |
| `events_of` | Its history, with the reason of each step |
| `command_to cancel 5` | Sends a command. The number is the `row_version` that `goal` shows now. The other commands are `pause` and `resume` |
| `calls_of` | Each question to the model, how it ended, and what it cost in paise. An empty `outcome` means: not recorded yet, the reserved amount counts |
| `windows` | What this customer has used on each day, and what all customers together have used in each month |

`goal`, `events_of` and `command_to` show no amounts. Only `calls_of` and `windows` do, and both only read.

## 2. The limits

Before each question to the model, 4 rupees 10 paise are reserved. That is the most that one question can cost. Afterwards the real cost replaces it. The question is asked only if this amount is still free in **all three** limits:

| Limit | Amount | Begins anew |
|---|---|---|
| One goal | 500 rupees, or less if the request says so (`max_model_spend_minor`) | Never |
| One customer, one day | 2,000 rupees | At midnight in India |
| All customers together, one month | 25,000 rupees | On the first of the month, midnight in India |

- The limits are fixed in the program (D-68). There is no command and no setting to raise one.
- A question whose result is unknown, or that a person stopped, is charged with the full 4 rupees 10 paise. This is on purpose: a real provider may send a bill for it.
- As long as the day or the month is used up, new goals are refused: HTTP 429, `spend_cap_reached`. The header `Retry-After` says in how many seconds the next day or month begins. Which one it was is only in the line of the API, as `limit_kind`.

## 3. The goal is in `paused_budget`

- **Means:** there was not enough money to go on. What was done is kept. The goal waits for a person, for at most 7 days. Then it is cancelled automatically (event `goal.budget_expired`).
- **Look at:** `events_of`. The reason in `goal.budget_paused` is one of these:

| Reason | What it is | Do |
|---|---|---|
| `budget_not_available` | One of the three limits is too short: for the next question, or for the whole plan. The event does not say which | See below |
| `cost_overrun` | One question cost more than was reserved. This should never happen | `MONITOR_FINDINGS.md`, `cost_overrun`. Do not resume before the reason is known |

**With `budget_not_available`:** find out which limit was too short.

1. Look in the terminal of `make worker` for a line `a plan costs more than is left` with this `goal_id`. Its `limit_kind` names the limit. If two are too short, it names the lowest.
2. No such line? Then compare `calls_of` and `windows` with the limits in section 2. There must be enough left for the next question, 4 rupees 10 paise. If the plan is ready but not begun, there must be enough for all its questions: the number of planned questions times 4 rupees 10 paise. The largest possible plan has 36 questions and needs 147 rupees 60 paise.

| `limit_kind` | Do |
|---|---|
| `goal` | Resuming never helps, because this limit never begins anew. Cancel the goal. If the work is still wanted, make a new goal, with a higher limit if it was set lower than 500 rupees |
| `tenant_day`, `global_month` | Wait until the new day or month has begun, then resume. **Nothing goes on by itself then** |
| `window_conflict`, or a line with `spend_window_conflict` | Two time zones are in use: section 5 |

To resume:

```bash
goal                      # shows row_version
command_to resume 6       # with the number that you saw
goal                      # a few seconds later: is it paused again?
```

Only a person with the role `business_owner` can resume. The helpers above use this role.

| Answer to `resume` | Means |
|---|---|
| 200 | The goal goes on where it stopped. A finished plan is looked at again, without a new question and without cost. If there is still not enough for it, the goal is in `paused_budget` again within seconds |
| 409 `invalid_transition` | Less than 4 rupees 10 paise is left in one of the limits, or the 7 days are over |
| 409 `version_conflict` | The goal has changed since you looked. Look again |
| 503 | The limits could not be read. Nothing was changed. If it stays: section 5 |

Each `resume` that is answered with 200 begins the 7 days anew, also if the goal pauses again.

**Cancel always works**, also without money.

## 4. The goal is `blocked`

- **Means:** the program cannot go on, and more tries would not help. It has stopped asking the model.
- **Nobody can resume a blocked goal in S04.** `resume` is refused with 409 `invalid_transition`. You can do two things:
  - **Cancel it** and make a new goal with a clearer text. This is the normal way.
  - **Wait.** At its deadline it becomes `failed` by itself.
  - **Do not pause it.** That helps nothing: a paused goal that was `blocked` cannot be resumed either (409 `invalid_transition`). After that, only cancel is left.
- **Look at:** `events_of`. The reason in `goal.blocked` says what to change:

| Reason | What it is | Do |
|---|---|---|
| `clarification_needed` | The model needs to know more | New goal, with the missing facts in the text. An answer to the question itself is only possible from S06 on |
| `plan_not_usable` | Two plans were refused, for example because they wanted a tool that does not exist. Or the model said that it cannot make a plan | Read the text of the goal. Does it give orders, such as "send" or "ignore the rules"? In S04 tools can only read. New goal, only with the aim |
| `context_too_large` | The text and the data are too long. Nothing was sent | New goal, with a shorter text |
| `task_not_done` | A task of the plan could not be finished: too many steps, answers that were refused twice, or a tool that failed | New goal. If it happens again with the same text, tell the developers |
| `model_not_available` | Twice there was no answer at all: an error, a timeout, or the agent worker died | Is the agent worker running, and what do its last lines say? Correct that first, then make a new goal. If the agent worker was running all the time: tell the developers |

A blocked goal costs nothing more. The questions that were already asked stay charged.

## 5. The time zone of the days and months

**The rule:** the API and the activity worker must count in the same time zone. The normal one is India (`Asia/Kolkata`), and then there is nothing to set. The setting is `REVENUEOS_SPEND_WINDOW_TZ`. It is not read from `infra/local/.env`; it comes only from the terminal in which you start `make api` and `make worker`.

The first program that books money in a day or a month decides the time zone for it. A program with another one can then book nothing in it. This keeps the limits safe, because nobody can count twice. But everything stands still:

- the activity worker writes `spend_window_conflict`, and the goal goes to `paused_budget`,
- the API answers 503 to new goals and to a resume from `paused_budget`.

### Do this

1. In **both** terminals, the one of `make api` and the one of `make worker`: press Ctrl-C, then
   ```bash
   echo "${REVENUEOS_SPEND_WINDOW_TZ:-not set, so India}"
   unset REVENUEOS_SPEND_WINDOW_TZ
   ```
2. See who holds the month:
   ```bash
   windows
   ```
   Look at the newest line with `month`. In India a month begins at 18:30 UTC on the last day of the month before.

| The newest month begins | Do |
|---|---|
| At `18:30:00` | The right time zone holds it. Start both programs again, and resume the goals that were paused. You are done |
| At another time | The wrong time zone booked first. See below |

### If the wrong time zone booked first

The India setting cannot book until this month is over. **Do not change the row in the database**: the money that it holds would be forgotten.

1. Start **both** programs with the time zone that holds the month. For example, if the month begins at `00:00:00`, it is UTC:
   ```bash
   REVENUEOS_SPEND_WINDOW_TZ=UTC make api
   REVENUEOS_SPEND_WINDOW_TZ=UTC make worker      # in the other terminal
   ```
   Do so each time, until the end of the month. The limits hold; only the day and the month begin at another hour.
2. Resume the goals that were paused.
3. Change back when the month changes, as below.

### Changing the time zone on purpose

**Only when a month changes.** In the middle of a month the new time zone is refused, as described above.

1. Before the end of the month: stop `make api` and `make worker`.
2. Wait until the new month has begun in **both** time zones. That can take up to 26 hours. If you start earlier, one program can still count in the old month and the other in the new one.
3. Start both with the new setting.

## 6. Stop all spending now

Press Ctrl-C in the terminal of `make worker`. No question is asked after that. Goals and money stay as they are, and `make worker` goes on where it stopped. A question that was being answered in this moment is charged in full.

The programs are gone after 20 seconds at the latest, also if the database does not answer. Then the last line of a program says `still_waiting`: `MONITOR_FINDINGS.md`, section 4.

A single goal: `command_to pause <row_version>`. It stops after at most about 6 seconds, also in the middle of a question.
