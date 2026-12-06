---
name: code-plantuml
description: "Creates PlantUML diagrams from descriptions or code, renders local .puml sources, and processes or validates PlantUML in Markdown. Use when asked for a PlantUML diagram, a PNG or SVG export, or a CI syntax check."
license: MIT
---

# PlantUML

1. Identify what the reader needs to see. Use the table to open only the syntax reference for that diagram. For an existing source, choose from its opening directive and contents.
2. Write one UTF-8 diagram per `.puml` file. Use a short lowercase kebab-case subject followed by the type, such as `dispatch-retry-sequence.puml`. Use stable aliases for nodes and label the important relationships.
3. For a diagram derived from a repository, also read [Codebase diagrams](references/codebase.md). For styling, open [Styling](references/styling.md) only when needed.
4. Run the bundled CLI's `prepare` before rendering or checking syntax. It discovers and reports installed tools and fetches PlantUML when missing. On failure, read [Common errors](references/errors.md), fix the reported cause, and retry at most twice. Report the last error if it persists.

| Show | Open |
|---|---|
| Messages ordered in time | [Sequence](references/sequence.md) |
| Types, members, and relationships | [Class](references/class.md) |
| Steps and branches | [Activity](references/activity.md) |
| Named states and triggering events | [State](references/state.md) |
| Software modules and interfaces | [Component](references/component.md) |
| Runtime nodes and deployed artifacts | [Deployment](references/deployment.md) |
| Actors and their goals | [Use case](references/use-case.md) |
| Specific instances and links | [Object](references/object.md) |
| Signal or state changes on a time axis | [Timing](references/timing.md) |
| Data entities and cardinality | [ER](references/er.md) |
| Scheduled tasks and dependencies | [Gantt](references/gantt.md) |
| Dated milestones | [Chronology](references/chronology.md) |
| Ideas and their branches | [Mind map](references/mind-map.md) |
| Deliverables and their decomposition | [WBS](references/wbs.md) |
| Nested data | [JSON and YAML](references/structured-data.md) |
| Networks and their connected hosts | [nwdiag](references/network.md) |
| Enterprise architecture elements | [ArchiMate](references/archimate.md) |
| Controls and field layout | [Salt](references/salt.md) |
| Existing ASCII boxes and arrows | [ditaa](references/ditaa.md) |

Use Python 3.9 or later. Resolve `scripts/plantuml_cli.py` relative to this skill, then run it from the project directory. This skill uses the official PlantUML CLI. The harness has no built-in or connected tool for this local workflow, and rendering uses no API or credentials.

```sh
python3 /path/to/plantuml_cli.py prepare
python3 /path/to/plantuml_cli.py render dispatch-retry-sequence.puml --format svg --output-dir images
python3 /path/to/plantuml_cli.py render diagrams-src/ --output-dir images
python3 /path/to/plantuml_cli.py markdown design.md --validate
python3 /path/to/plantuml_cli.py markdown export.md --replace --output-dir images
```

Render defaults to PNG. Supply multiple files or a directory of immediate `.puml` children for batch rendering. Images keep the source stem. Markdown renders top-level backtick or tilde `plantuml` and `puml` fences and inline relative links to `.puml` files. Fences use the document stem and a two-digit ordinal. Links to the same source reuse its image. The default output directory is `diagrams/` in the current directory for `render` and beside the Markdown document for `markdown`. An explicit output path is relative to the current directory.

Use `--validate` for a CI check with no output files or Markdown edits. Use `--replace` on a copy to prepare an import into Confluence or Notion. Keep the resulting images and upload or import them with the Markdown as your destination requires.

Use `check` for read-only, offline discovery. The CLI tries a working `plantuml` on PATH first, then `PLANTUML_JAR`, then `~/.local/share/plantuml/plantuml.jar`, then other common local locations. It reports PlantUML with `-version` and Graphviz with `dot -V`. If the Java on PATH fails `java -version`, the CLI reports that failure and tries `JAVA_HOME` and `/usr/bin/java`.

When PlantUML is missing, run `prepare` through the harness's native permission flow. It uses the repository's PlantUML pin in `.tool-versions` with an existing asdf plugin, then Homebrew where available on macOS, otherwise the official GitHub release jar. The GitHub route verifies the published asset SHA-256 before activating a versioned jar in `~/.local/share/plantuml/`. Report the installation route, any Java fallback, and the versions found. Distribution packages such as apt often carry older versions. See [Common errors](references/errors.md) when a pinned install or download fails.

Render with self-contained sources under PlantUML's SANDBOX profile. For a CI syntax check, provision PlantUML first and run `markdown --validate` offline.
