# Timing

Declare lanes with `robust` for digital-style signals or `concise` for named states. `@N` sets a timestamp for the changes below it. State the time unit in the title.

```plantuml
@startuml
title Label request (milliseconds)
robust "Print trigger" as Trigger
concise "Printer" as Printer
@0
Trigger is low
Printer is Idle
@5
Trigger is high
Printer is Printing
@20
Trigger is low
Printer is Idle
@enduml
```
