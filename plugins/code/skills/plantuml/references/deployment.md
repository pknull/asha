# Deployment

Use nodes for runtime hosts or environments and nested artifacts for what runs on them. Label inter-node paths with a verified protocol or transport.

```plantuml
@startuml
node "Counter terminal" as Counter
node "Print host" as Host {
  artifact "label-worker" as Worker
}
node "Label printer" as Printer
Counter --> Host : HTTPS
Worker --> Printer : IPP
@enduml
```
