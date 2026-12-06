# Sequence

Use a sequence diagram for one interaction with an explicit order. Declare the participants in reading order. Use solid arrows for requests, dashed arrows for replies, and `alt` or `loop` only where the trace branches or repeats.

```plantuml
@startuml
actor Clerk
participant "Parcel desk" as Desk
queue "Label jobs" as Jobs
Clerk -> Desk: Request label
alt address present
  Desk -> Jobs: Enqueue label
  Desk --> Clerk: Job number
else address missing
  Desk --> Clerk: Ask for address
end
@enduml
```
