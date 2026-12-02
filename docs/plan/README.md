# Group 7 staged build plan

Written 2 December 2026 from the proposal, the architecture handoff, and the repository
(branch `new_try`, commit `63f795f`, simulator submodule `7b8835f`).

| Read | Content |
| --- | --- |
| [00-flaws.md](00-flaws.md) | Problems found, with evidence, and the decisions the team must confirm |
| [01-architecture.md](01-architecture.md) | Three-layer design, folder tree, rules |
| [02-contracts.md](02-contracts.md) | Simulator behaviour, database, API, Pico protocol, state machines |
| [stages/](stages/) | One file per stage: context, files, build steps, tests, gate |
| [../../AGENTS.md](../../AGENTS.md) | Standing rules for the coding agent. `CLAUDE.md` imports it so Claude Code loads it |

## Setup (once)

```bash
git checkout new_try && git pull
git checkout -b rebuild/main
# copy CLAUDE.md, AGENTS.md and docs/plan/ from this pack into the repository root, then
git add CLAUDE.md AGENTS.md docs/plan && git commit -m "Add staged build plan"
git submodule update --init --recursive
```

## The stage loop

1. Branch `stage/NN-short-name` from `rebuild/main`.
2. Open a new Claude Code conversation in Plan mode and paste the prompt below with the stage number.
3. Approve the plan. Claude Code builds and reports the gate results.
4. A **different team member** runs the gate again on their own machine and reads the diff.
5. All items pass: merge the PR into `rebuild/main`, `git tag stage-NN-done`, tick the tracker.
6. Anything fails: fix on the same branch. The next stage does not start.

### Prompt for Claude Code

```text
Read AGENTS.md, docs/plan/01-architecture.md, docs/plan/02-contracts.md and
docs/plan/stages/stage-NN-<name>.md.

Implement stage NN only. First list the files you will create or change and any
question or contradiction you see. If there is none, implement, run every Gate
command, and report as described under "Finishing a stage" in AGENTS.md.

Do not start the next stage.
```

### Prompt for the reviewer's agent (optional second pass)

```text
Review the diff of this branch against docs/plan/stages/stage-NN-<name>.md and AGENTS.md.
Do not change code. Report: files outside the stage list, layer or safety invariant
violations, requirements in the stage that are missing, and tests that do not test
what they claim.
```

## Stage tracker and calendar

The proposal ends with sprint 8 on **13 December**. This leaves 11 days. The dates are tight.

| Done | Stage | Result you can demonstrate | Target date |
| --- | --- | --- | --- |
| [ ] | 00 [Decisions and spikes](stages/stage-00-decisions-and-spikes.md) | Open questions answered, Pico reaches a laptop | Thu 3 Dec |
| [x] | 01 [Skeleton, layers, Docker](stages/stage-01-skeleton.md) | `docker compose up` starts four services | Thu 3 Dec |
| [x] | 02 [Desk data and monitoring](stages/stage-02-monitoring.md) | Simulator readings stored in PostgreSQL | Fri 4 Dec |
| [x] | 03 [Accounts and read API](stages/stage-03-accounts-api.md) | Login with two roles, desk API | Sat 5 Dec |
| [x] | 04 [Dashboard](stages/stage-04-dashboard.md) | Live floor plan in the browser | Sat 5 Dec |
| [ ] | 05 [Claims and manual control](stages/stage-05-claims-control.md) | User claims a desk and moves it | Sun 6 Dec |
| [ ] | 06 [Warnings, cancellation, mock Pico](stages/stage-06-safety.md) | Group move only after warning and clearance | Mon-Tue 7-8 Dec |
| [ ] | 07 [Pico W firmware](stages/stage-07-firmware.md) | Real LED, buzzer and button | Wed 9 Dec |
| [ ] | 08 [Cleaning schedules](stages/stage-08-cleaning.md) | Scheduled raise and return | Wed 9 Dec |
| [ ] | 09 [Sitting reminders](stages/stage-09-reminders.md) | Slow red reminder, acknowledge, snooze. **MVP** | Thu 10 Dec |
| [ ] | 10 [Additional features](stages/stage-10-extras.md) | Stand-up, usage report, maintenance flags | Fri 11 Dec |
| [ ] | 11 [Integration and delivery](stages/stage-11-delivery.md) | CI, end-to-end run, demo script | Sat-Sun 12-13 Dec |

Preparation may overlap (one person can wire the Pico while another reviews stage 05), but
code is merged strictly in stage order.

### Two checkpoints

- **Sun 6 Dec, evening.** If the stage 05 gate has not passed, stop the rebuild. Take the
  existing `refactor-trying` branch and restructure it into the layers of `01-architecture.md`,
  using the gates of stages 06 to 09 as the acceptance list.
- **Thu 10 Dec, evening.** If the stage 09 gate has not passed, skip stage 10 completely.

### Cut order if time runs out

1. Stage 10 (all additional features).
2. Playwright test in stage 11 (replace with the manual demo script).
3. Floor plan position editing (set positions through the API).

Never cut: the warning and clearance rules, their tests, or the stage 11 restart checks.
