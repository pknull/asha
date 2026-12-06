# State

Name the durable states of one subject. Label transitions with the event and, when useful, its guard. `[*]` marks an entry or exit. Declare states with `state "Display name" as Alias` when the label contains spaces.

```plantuml
@startuml
[*] --> Pending
Pending --> Packed : seal
Packed --> Shipped : scan [manifest ready]
Shipped --> [*]
@enduml
```
