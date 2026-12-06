# Component

Name modules or services and label dependency arrows with their direction and purpose. Use `interface` for a contract the reader needs to identify. Use `package` for a meaningful boundary.

```plantuml
@startuml
component "Parcel intake" as Intake
component "Label service" as Labels
database "Job records" as Records
Intake ..> Labels : requests label
Labels --> Records : stores print status
@enduml
```
