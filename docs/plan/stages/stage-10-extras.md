# Stage 10: Additional features

**Goal:** group stand-up window, usage report, maintenance flags.
**Requires:** stage 09 gate (MVP). **Skip the whole stage if the 10 December checkpoint fails.**

Build the three parts as three separate pull requests in this order, so any can be dropped.

## Files

```text
10a stand-up
  Domain/schedule_rules.py schedule_service.py   Tests/test_schedule_service.py
  frontend/src/components/ScheduleForm.jsx ScheduleList.jsx
10b usage report
  Domain/models.py ports.py analytics_service.py
  Data/unit_of_work.py repositories/analytics_repository.py
  UI/routes/analytics.py  UI/schemas/analytics.py  main.py
  Tests/fakes.py test_analytics.py test_analytics_repository.py
  frontend/src/api/analytics.js  pages/AnalyticsPage.jsx  components/UsageTable.jsx  App.jsx
10c maintenance
  Domain/models.py ports.py maintenance_service.py
  Data/tables.py unit_of_work.py repositories/maintenance_repository.py  migrations/versions/0010_maintenance.py
  UI/routes/maintenance.py  UI/schemas/analytics.py  main.py config.py workers.py
  Tests/fakes.py test_maintenance.py test_maintenance_repository.py
  frontend/src/api/maintenance.js  pages/MaintenancePage.jsx  App.jsx
  .env.example
```

## Build

**10a.** Accept `type:"standup"`. Same engine, same warnings, batch kinds `standup_raise` and
`standup_return`. Raise target: claimant's standing height, else `target_height_mm`. Return:
claimant's sitting height, else `return_height_mm`. No other differences.

**10b.** `GET /analytics/usage?days=7` (1..30), manager only:
`[{"desk_id","name","movements","sitting_seconds","standing_seconds","unknown_seconds",
"error_events","data_from"}]`. `movements` is the sum of positive differences of
`activations_counter` between consecutive readings (resets are ignored). Time comes from
`posture_intervals` clipped to the period. **No user names or per-user figures** (F28).
`data_from` shows when recording began. A plain table, no chart library.

**10c.** Every 60 s: flag a desk when, in the last 7 days and after the last closed flag of
that rule, it has at least `MAINTENANCE_ERROR_THRESHOLD` error events plus new fault
incidents (rule `errors`) or `MAINTENANCE_ACTIVATION_THRESHOLD` movements (rule
`activations`). One open flag per desk and rule. The reason states the numbers. Wording is
"needs attention", never a predicted failure.

## Gate

- [ ] All tests pass, 0 skipped.
- [ ] 10a: stand-up window runs with warnings and returns.
- [ ] 10b: after two manual moves the report shows them; a user gets 403.
- [ ] 10c: with threshold 1, produce a collision: one flag; close it: it stays closed until a
      new event.
