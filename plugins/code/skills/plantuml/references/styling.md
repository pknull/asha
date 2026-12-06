# Styling

Start with plain labels and check the diagram's reading order. Set a local bundled theme near the opening directive. Use `skinparam` sparingly where the chosen diagram supports it. Theme and skinparam precedence can vary with the diagram and PlantUML version, so inspect the rendered result.

```plantuml
@startuml
!theme plain
skinparam backgroundColor #FAFAFA
skinparam ArrowColor #324A5F
actor Clerk
participant "Parcel desk" as Desk
Clerk -> Desk: Print label
Desk --> Clerk: ✓ Queued
@enduml
```

Use a symbol only when it conveys a status or distinction. Pair it with text so the meaning survives a missing glyph or a monochrome export. Keep source text in UTF-8 and confirm the installed font covers the glyphs.
