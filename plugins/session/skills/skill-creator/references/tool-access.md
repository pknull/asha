# Tool access

Read this when a skill reaches a system outside the working tree: a service,
an account, a binary the harness does not ship. Record the chosen route in the
skill's body and say why the higher routes do not fit.

## Route order

1. **Built-in**: the harness's own tools and its connected MCP servers. No
   install, and the skill handles no secret.
2. **CLI**: the system's official command-line tool, when no built-in route
   covers the operation or the built-in route is unreliable for it.
3. **API**: direct calls to the official API with an official token. Never a
   browser session, cookie or private web backend.

A skill may name a lower route as its fallback when the higher one is absent.
Skip a route only for a stated reason, such as a connector that drops a field
the skill needs.

## CLI routes

**Check before using.** Find the tool (`command -v`, a documented environment
variable, then the user-level location below) and run its version or help
command. Checks make no network call and change nothing. State the minimum
version when the skill depends on one.

**Install when missing or too old,** in this order, and report which route
was used:

1. The project's pinned tool policy, when it pins the tool (for example an
   asdf `.tool-versions`). Satisfy the pin; do not add plugins, edit the
   version file or substitute another version.
2. The platform package manager, where its package is current (Homebrew on
   macOS, for example). Distribution packages are often years behind: mention
   them, do not prefer them.
3. The official release artifact for the platform and architecture, saved to
   a user-level location (`~/.local/bin`, or `~/.local/share/<tool>/` for a
   jar or bundle) through a temporary file, and verified against the
   published SHA-256 before it replaces anything. Refuse on a mismatch.

Never pipe a downloaded script into a shell, and never install system-wide
from a skill. Downloads and installs go through the harness's own permission
prompt; a skill does not try to avoid it. A tool's own login (`gh auth login`,
`gcloud auth login`) is the user's to run: tell them the command.

## Secrets

Read secrets from environment variables. The `asha` wrapper exports them from
`~/.asha/secrets.env` at launch (see `docs/secrets.md`).

- Name each variable in the skill's description, as "Requires NAME from the
  Asha secrets wrapper", and add it to `secrets.example`.
- When one is missing, stop and say which variable to add to
  `~/.asha/secrets.env`, and that the session must be launched through
  `asha`.
- Never ask the user to paste a secret into the conversation. Never write one
  to a file, a log or a command-line argument; pass it by environment or
  standard input.
