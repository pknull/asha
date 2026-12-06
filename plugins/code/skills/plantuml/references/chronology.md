# Chronology and timeline

For a calendar timeline of events, use dated milestones on a single Gantt axis. Pick an axis scale that fits the event range. Give each milestone a short event label. PlantUML distributions may also provide a native `@startchronology` format. The example uses the Gantt milestone syntax for portability.

```plantuml
@startgantt
Project starts 2026-02-02
printscale weekly
[Depot opens] happens 2026-02-02
[First label printed] happens 2026-02-04
[First parcel delivered] happens 2026-02-10
@endgantt
```
