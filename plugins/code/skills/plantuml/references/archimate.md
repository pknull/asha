# ArchiMate

Use the native `archimate` element syntax. Name the enterprise architecture layer, element kind, and relationship according to the project's model. Label the connection so the intended meaning is visible in plain text.

```plantuml
@startuml
archimate #Business "Parcel dispatch" as Dispatch <<business-process>>
archimate #Application "Label printing" as Printing <<application-service>>
Printing --> Dispatch : serves
@enduml
```
