# Entity relationship

Use information-engineering crow's feet with `entity`. A leading `*` marks a mandatory attribute. Use `||` for exactly one, `o|` for zero or one, and `o{` for zero or many on the right. Mirror the markers at a left endpoint.

```plantuml
@startuml
entity "Dispatch" as Dispatch {
  * dispatch_id : integer <<PK>>
}
entity "Parcel" as Parcel {
  * parcel_id : integer <<PK>>
  --
  * dispatch_id : integer <<FK>>
}
Dispatch ||--o{ Parcel : includes
@enduml
```
