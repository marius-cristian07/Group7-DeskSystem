# Scheduled cleaning

An enabled schedule chooses saved desk IDs, cleaning and return heights, and whole-minute start and end times in Europe/Copenhagen. Windows can cross midnight. A skipped spring clock time cannot authorize movement. Each local occurrence date can be claimed once.

The scheduler checks the current schedule under lock and persists the exact desks, heights and UTC window for the claim. Only the due minute can initiate a warning. The warning countdown may extend beyond that minute. Both phases require a Pico warning and final button sample. A return requires a confirmed raise. Disabling a schedule suppresses future starts while preserving an authorized return.

A missed start or return can require inspection. The scanner currently checks yesterday and today. Edits and re-enabling set a new effective time. An overdue movement can remain linked and monitored until its final outcome. The dashboard exposes refusal reasons and paged run history.

Cancel a current warning from the shared warning panel before dispatch. The run endpoint also supports cancellation between phases. Cancelling after a raise can leave desks elevated. The two return-cancellation entry points currently differ in whether a review is required (F48). [Finding status](refactoring-progress.md)

[Movement warnings and monitoring](group-operations.md) · [Review and blockers](s6-3-review-workflow.md) · [Setup](../SETUP.md)
