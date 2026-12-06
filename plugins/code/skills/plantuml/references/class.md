# Class

Show named types and the members that matter to the design. Put multiplicities beside the endpoints they describe. Read `<|--` as inheritance. Use `*--` for composition only when the whole owns the part's lifetime.

```plantuml
@startuml
interface Pricer {
  +quote(): Money
}
class WeightPricer
class Parcel {
  -weightGrams: int
}
Pricer <|.. WeightPricer
WeightPricer ..> Parcel : prices
@enduml
```
