---
name: devops-asdf
description: "Diagnose asdf project version selection and shims, and install authorized, pinned tool dependencies. Use when checking .tool-versions, investigating a missing or wrong runtime, or installing a project's asdf-managed dependencies."
---

# Check and install asdf dependencies

Work in the target checkout and use the shell environment that runs the
failing or dependent command. The project's tool-version policy controls
version selection. A diagnosis alone leaves installed tools and settings as
they are.

## Check the pin and the executable

From the target directory, check `command -v asdf` and `asdf --version`.
Use the installed help if the command syntax differs. Consult the project's
setup instructions for its version file and any legacy version-file policy.

- Run `asdf current` for the relevant set of tools, or
  `asdf current <tool>` for one. Record the selected version, the file or
  override supplying it, and whether asdf reports it installed. An
  inherited pin can come from a parent directory.
- Use `asdf plugin list` to check whether the tool's plugin is installed
  and `asdf list <tool>` to check installed versions. For the command
  the project actually runs, compare `command -v <executable>` with
  `asdf which <executable>`. The former can resolve to an asdf shim
  while the latter identifies the versioned binary.
- If the results differ from the failing process, check its working
  directory, PATH, asdf data directory, and the relevant
  `ASDF_<TOOL>_VERSION` override. Check only the specific settings needed.
  Avoid dumping the environment. Diagnose a missing version, wrong pin,
  missing shim, and another executable earlier on PATH as distinct cases.

## Install the requested pins

1. Identify the missing tool and exact approved version from the project's
   policy. For a request to install all project dependencies, enumerate
   the missing pins first. Treat `system` and `path:` entries as existing
   executable locations to verify. Resolve ambiguous fallback lists or
   floating versions before choosing what to install.
2. With authorization for those installs, run
   `asdf install <tool> <version>` for the missing pins using the existing
   trusted plugin. The install may download software and run plugin
   hooks. If asdf, a plugin, or an OS dependency is missing, report the
   prerequisite and follow the project's approved setup route. Installing
   a tool version, adding or updating a plugin, editing the project's
   pins, and changing shell startup files have distinct effects. Each
   needs authorization for its own scope.
3. Rerun `asdf current <tool>`, `asdf which <executable>`, and the
   executable's version check in the same context as the original
   command. If the installed version still fails to resolve, diagnose
   PATH and shim state before retrying. Use a targeted
   `asdf reshim <tool> <version>` only when a missing or stale shim is
   the established cause and the requested scope covers changing it.

Report the requested pin and its source, the actual executable and version,
and any prerequisite that remains unresolved. Project package dependencies
belong to the repository's own setup command once the runtime works.
