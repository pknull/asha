# Object

Show a snapshot with concrete instances and selected values. Label the links if readers need to know their role.

```plantuml
@startuml
object "parcel-042 : Parcel" as Parcel {
  destination = North Pier
  weightGrams = 840
}
object "bin-07 : Bin" as Bin
Parcel -- Bin : assigned to
@enduml
```
