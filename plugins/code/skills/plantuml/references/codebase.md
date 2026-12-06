# Diagrams from a codebase

Choose the question first, then read the nearest evidence. Module manifests, entry points, imports, and injected interfaces inform component boundaries. Container and deployment manifests define deployment units, networks, and mounted stores. Trace one normal entry point through calls, queue publication, consumers, and persistence for a sequence diagram. Mark a configured option or inferred relationship explicitly and omit unverified hosts or calls.

## Worked example

An invented parcel application contains a `POST /labels` handler that publishes a job, a worker that consumes the queue, and a worker database write after printing. Its deployment manifest runs the handler and worker separately and declares an external queue and database.

- **Component.** Draw the intake module, job consumer, printer integration, queue, and job store. Label which component publishes, consumes, or writes.
- **Deployment.** Use the two declared runtime services and the two external resources. Connect them using the manifest's configured endpoints.
- **Sequence.** Trace the following request. Add an error or retry branch only if the corresponding code path supports it.

```plantuml
@startuml
actor Clerk
participant "Intake API" as API
queue "Label queue" as Queue
participant "Label worker" as Worker
participant Printer
database "Job store" as Store
Clerk -> API: POST /labels
API -> Queue: Publish label job
API --> Clerk: 202 Accepted
Queue -> Worker: Deliver job
Worker -> Printer: Print label
Worker -> Store: Record completion
@enduml
```
