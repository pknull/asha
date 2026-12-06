# Common render errors

The CLI keeps the PlantUML diagnostic and adds a category. Read the first actionable line before changing the source.

| Category or message | Check |
|---|---|
| `syntax`, `ERROR`, or a line number | Check both delimiters, declare aliases before using them, and balance braces and branch terminators. The reported line is within the diagram sent to the renderer. For a shorthand Markdown fence it includes the inserted opening directive. |
| `graphviz`, missing `dot` | Run `check` and verify `dot -V` or the `GRAPHVIZ_DOT` path. Some layout types need Graphviz. |
| `java`, inaccessible jar or unsupported class version | Run `check`. Verify `java -version` and that the selected local PlantUML jar can run on that runtime. |
| Java shim reports no version selected | Read the fallback line from `check`. The CLI tries `JAVA_HOME` and `/usr/bin/java` with no changes to asdf settings. |
| PlantUML missing | Run `prepare`. A repository pin requires an existing asdf PlantUML plugin. Without a pin, use Homebrew on macOS when available or the official release jar. |
| Missing SHA-256 or digest mismatch | Read the GitHub release asset error. `prepare` requires a published SHA-256 matching the downloaded bytes before activating the jar. |
| `include`, missing file, or an access denial | Use a self-contained diagram and a bundled theme. The renderer requests PlantUML's SANDBOX profile, which restricts external reads. |
| `font` or missing glyph | Select an installed font with the required glyphs or pair a simpler symbol with text. |
| `timeout` or `renderer` | Try the smallest diagram that still shows the problem. Check PlantUML and Graphviz versions before retrying. |

Re-run the same command after an identified fix. Stop after two retries and report the source, line when available, and remaining diagnostic.
