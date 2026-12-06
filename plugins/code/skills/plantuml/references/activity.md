# Activity

Use the `start` / `stop` activity syntax for workflows. Delimit an action with a colon and semicolon. Close decisions with `endif`, and use `fork`, `fork again`, and `end fork` for concurrent branches.

```plantuml
@startuml
start
:Read parcel label;
if (Label legible?) then (yes)
  :Route parcel;
else (no)
  :Send to inspection;
endif
stop
@enduml
```
