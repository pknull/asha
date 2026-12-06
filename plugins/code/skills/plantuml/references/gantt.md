# Gantt

Declare the project start, task durations, and scheduling dependencies. Use calendar dates when they matter. Check that dependency direction agrees with the schedule.

```plantuml
@startgantt
Project starts 2026-02-02
[Prepare labels] lasts 2 days
[Pack parcels] lasts 3 days
[Pack parcels] starts at [Prepare labels]'s end
@endgantt
```
