# Use case

Use actors for roles and use cases for goals they can complete. Place the cases inside the system boundary. Use `<<include>>` for a required shared behavior.

```plantuml
@startuml
left to right direction
actor Clerk
rectangle "Parcel desk" {
  usecase "Print parcel label" as Print
  usecase "Verify address" as Verify
}
Clerk --> Print
Print ..> Verify : <<include>>
@enduml
```
