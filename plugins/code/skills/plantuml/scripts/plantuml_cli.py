#!/usr/bin/env python3
"""Prepare PlantUML, then render and check local diagrams."""

import argparse
from dataclasses import dataclass
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen


TIMEOUT = 60
INSTALL_TIMEOUT = 600
SYSTEM_JAVA = Path("/usr/bin/java")
RELEASE_API = "https://api.github.com/repos/plantuml/plantuml/releases/latest"
RELEASE_DOWNLOAD = "https://github.com/plantuml/plantuml/releases/download"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DIRECTIVE = re.compile(r"^\s*@(start|end)([a-z]+)\b", re.IGNORECASE | re.MULTILINE)
FENCE = re.compile(r"^ {0,3}(?P<marker>`{3,}|~{3,})(?P<info>[^\r\n]*)")
INLINE = re.compile(
    r"(?<!`)(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`)"
    r"|(?<![!\\])\[(?P<label>[^\[\]\r\n]*)\]\("
    r"[ \t]*(?:<(?P<angle>[^<>\r\n]+)>|(?P<bare>[^()\s<>]+))"
    r"""(?:[ \t]+(?:"[^"\r\n]*"|'[^'\r\n]*'|\([^()\r\n]*\)))?[ \t]*\)"""
)
ERRORS = (
    (r"no dot executable|graphviz|cannot run program [\"']?dot", "graphviz",
     "Run check and verify dot or GRAPHVIZ_DOT."),
    (r"unable to access jarfile|invalid or corrupt jarfile|unsupportedclassversionerror|"
     r"could not find or load main class", "java",
     "Check Java compatibility and the selected PlantUML jar."),
    (r"cannot include|cannot open|could not open|access denied|security profile", "include",
     "Use a self-contained source with a bundled theme."),
    (r"syntax error|error line|some diagram description contains errors|^error\s*$", "syntax",
     "Check the reported line and the syntax reference for this diagram type."),
    (r"font|glyph", "font", "Check the renderer's fonts or simplify the affected symbols."),
)


class DiagramError(Exception):
    pass


@dataclass(eq=False)
class Diagram:
    location: str
    stem: str
    source: str


@dataclass
class Occurrence:
    diagram: Diagram
    start: int
    end: int
    label: str
    trailing: str = ""


@dataclass
class Renderer:
    command: list
    env: dict
    version: str


def invoke(command, source=None, overrides=None, timeout=TIMEOUT):
    env = dict(os.environ, PLANTUML_SECURITY_PROFILE="SANDBOX")
    env.pop("DISPLAY", None)
    env.update(overrides or {})
    return subprocess.run(
        command, input=source, env=env, capture_output=True, timeout=timeout,
    )


def version_line(command, overrides=None):
    try:
        result = invoke(command, overrides=overrides)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DiagramError(f"{' '.join(command)}: {exc}") from exc
    # Java and Graphviz normally write their versions to stderr.
    streams = (result.stderr, result.stdout) if result.returncode else (result.stdout, result.stderr)
    detail = next((stream.strip().decode("utf-8", "replace") for stream in streams if stream.strip()), "")
    first_line = detail.splitlines()[0] if detail else ""
    if result.returncode or not first_line:
        raise DiagramError(f"{' '.join(command)} failed (exit {result.returncode}): "
                           f"{first_line or 'no version output'}")
    return first_line


def find_java():
    path_java = shutil.which("java")
    home = os.environ.get("JAVA_HOME")
    home_java = str(Path(home).expanduser() / "bin/java") if home else None
    system_java = str(SYSTEM_JAVA) if SYSTEM_JAVA.is_file() else None
    for java in dict.fromkeys(filter(None, (path_java, home_java, system_java))):
        try:
            version = version_line([java, "-version"])
        except DiagramError as exc:
            print(f"Java: {exc}", file=sys.stderr)
            continue
        if java != path_java:
            print(f"Java: using fallback {java} — {version}", file=sys.stderr)
        return java, version
    return None, None


def java_overrides(java):
    if not java or java == shutil.which("java"):
        return {}
    return {
        "JAVA_HOME": str(Path(java).resolve().parent.parent),
        "PATH": str(Path(java).parent) + os.pathsep + os.environ.get("PATH", os.defpath),
    }


def jar_locations():
    explicit = os.environ.get("PLANTUML_JAR")
    locations = (
        Path.home() / ".local/share/plantuml/plantuml.jar",
        Path("/usr/share/plantuml/plantuml.jar"),
        Path("/usr/share/java/plantuml.jar"),
        Path("/usr/local/share/java/plantuml.jar"),
        Path("/opt/homebrew/opt/plantuml/libexec/plantuml.jar"),
        Path("/usr/local/opt/plantuml/libexec/plantuml.jar"),
    )
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            print(f"PlantUML: missing jar at PLANTUML_JAR={path}", file=sys.stderr)
        return (path, *locations)
    return locations


def project_pin():
    directory = Path.cwd()
    for parent in (directory, *directory.parents):
        versions = parent / ".tool-versions"
        if versions.is_file():
            for line in versions.read_text(encoding="utf-8").splitlines():
                parts = line.partition("#")[0].split()
                if parts and parts[0] == "plantuml":
                    if len(parts) < 2:
                        raise DiagramError(f"{versions}: missing PlantUML version")
                    return parts[1], versions
        if (parent / ".jj").exists() or (parent / ".git").exists() or parent == Path.home():
            break
    return None


def renderer(command, overrides):
    return Renderer(command, overrides, version_line([*command, "-version"], overrides))


def jar_renderer(java, jar):
    return renderer([java, "-Djava.awt.headless=true", "-DPLANTUML_SECURITY_PROFILE=SANDBOX",
                     "-jar", str(jar.resolve())], {})


def homebrew():
    if sys.platform == "darwin":
        return shutil.which("brew", path=os.pathsep.join(
            (os.environ.get("PATH", os.defpath), "/opt/homebrew/bin", "/usr/local/bin")
        ))
    return None


def find_plantuml(java):
    overrides = java_overrides(java)
    executable = shutil.which("plantuml")
    if executable:
        try:
            return renderer([executable], overrides)
        except DiagramError as exc:
            print(f"PlantUML: {exc}", file=sys.stderr)

    jar_error = None
    for jar in filter(Path.is_file, jar_locations()):
        if not java:
            jar_error = DiagramError(f"found {jar}, but no working Java "
                                     f"(checked PATH, JAVA_HOME and {SYSTEM_JAVA})")
            break
        try:
            return jar_renderer(java, jar)
        except DiagramError as exc:
            print(f"PlantUML: {exc}", file=sys.stderr)
            jar_error = exc

    pin = project_pin()
    asdf = shutil.which("asdf") if pin else None
    if asdf:
        try:
            return renderer([asdf, "exec", "plantuml"], dict(overrides, ASDF_PLANTUML_VERSION=pin[0]))
        except DiagramError as exc:
            print(f"PlantUML: {exc}", file=sys.stderr)
    brew = homebrew()
    if brew:
        executable = Path(brew).parent / "plantuml"
        if executable.is_file():
            return renderer([str(executable)], overrides)
    if jar_error:
        raise jar_error
    return None


def fetch_release(directory):
    metadata = Request(RELEASE_API, headers={"Accept": "application/vnd.github+json"})
    with urlopen(metadata, timeout=TIMEOUT) as response:
        release = json.load(response)
    if not isinstance(release, dict) or not isinstance(release.get("assets"), list):
        raise DiagramError("GitHub release metadata is missing its asset list")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(r"v\d+\.\d+\.\d+", tag, re.ASCII):
        raise DiagramError("GitHub release has an unrecognized PlantUML version tag")
    filename = f"plantuml-{tag[1:]}.jar"
    asset = next((asset for asset in release["assets"]
                  if isinstance(asset, dict) and asset.get("name") == filename), {})
    download = f"{RELEASE_DOWNLOAD}/{tag}/{filename}"
    digest = asset.get("digest")
    if asset.get("browser_download_url") != download:
        raise DiagramError(f"GitHub release does not list the official {filename} asset")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise DiagramError(f"GitHub did not publish a SHA-256 digest for {filename}")

    directory.mkdir(parents=True, exist_ok=True)
    versioned = directory / filename
    current = directory / "plantuml.jar"
    with TemporaryDirectory(dir=directory, prefix=".plantuml-") as staging:
        staged_jar = Path(staging) / filename
        sha256 = hashlib.sha256()
        with urlopen(download, timeout=TIMEOUT) as response, staged_jar.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                sha256.update(chunk)
                output.write(chunk)
        if f"sha256:{sha256.hexdigest()}" != digest.lower():
            raise DiagramError(f"SHA-256 mismatch for {filename}; refusing to install it")
        staged_link = Path(staging) / current.name
        staged_link.symlink_to(filename)
        staged_jar.replace(versioned)
        staged_link.replace(current)
    print(f"PlantUML: verified SHA-256 and installed {versioned}", flush=True)
    return versioned


def install_command(command, overrides):
    try:
        result = invoke(command, overrides=overrides, timeout=INSTALL_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise DiagramError(f"{' '.join(command)} exceeded {INSTALL_TIMEOUT}s") from exc
    if result.returncode:
        details = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
        raise DiagramError(f"{' '.join(command)} failed (exit {result.returncode}): {details}")
    return result.stdout.decode("utf-8", "replace")


def install_plantuml(java):
    overrides = java_overrides(java)
    pin = project_pin()
    if pin:
        version, versions = pin
        print(f"PlantUML install route: asdf ({version} from {versions})", flush=True)
        asdf = shutil.which("asdf")
        if not asdf or "plantuml" not in install_command([asdf, "plugin", "list"], {}).splitlines():
            raise DiagramError(f"{versions} pins PlantUML. Use an existing asdf PlantUML plugin to satisfy it.")
        overrides["ASDF_PLANTUML_VERSION"] = version
        if version != "system" and not version.startswith("path:"):
            install_command([asdf, "install", "plantuml", version], overrides)
        return renderer([asdf, "exec", "plantuml"], overrides)
    brew = homebrew()
    if brew:
        print("PlantUML install route: Homebrew", flush=True)
        install_command([brew, "install", "plantuml"], overrides)
        prefix = install_command([brew, "--prefix", "plantuml"], overrides).strip()
        return renderer([str(Path(prefix) / "bin/plantuml")], overrides)

    print("PlantUML install route: official GitHub release jar", flush=True)
    try:
        jar = fetch_release(Path.home() / ".local/share/plantuml")
    except (OSError, HTTPException, ValueError) as exc:
        raise DiagramError(f"could not fetch the official PlantUML jar: {exc}") from exc
    if not java:
        raise DiagramError(f"installed {jar}, but a working Java is required to run it")
    return jar_renderer(java, jar)


def plantuml_command():
    java, _ = find_java()
    selected = find_plantuml(java)
    if not selected:
        raise DiagramError("missing PlantUML command and jar. Run prepare to install PlantUML.")
    return selected


def check(prepare=False):
    java, version = find_java()
    if java:
        print(f"Java: {java} — {version}")
    else:
        print(f"Java: missing a working runtime (checked PATH, JAVA_HOME and {SYSTEM_JAVA})")
    dot = shutil.which(os.environ.get("GRAPHVIZ_DOT") or "dot")
    dot_version = None
    if dot:
        try:
            dot_version = version_line([dot, "-V"])
        except DiagramError as exc:
            print(f"Graphviz: {exc}")
        else:
            print(f"Graphviz: {dot} — {dot_version}")
    else:
        print("Graphviz: missing (dot on PATH or GRAPHVIZ_DOT)")
    try:
        selected = find_plantuml(java)
        if not selected and prepare:
            selected = install_plantuml(java)
    except DiagramError as exc:
        print(f"PlantUML: {exc}")
        return 1
    if not selected:
        print("PlantUML: missing (run prepare to install)")
        return 1
    print(f"PlantUML: {' '.join(selected.command)} — {selected.version}")
    return 0 if prepare or (java and dot_version) else 1


def diagram_source(location, text, wrap=False):
    # Normalize newlines for the renderer while retaining Markdown offsets separately.
    source = text.replace("\r\n", "\n").replace("\r", "\n").strip("\ufeff\n")
    directives = [(kind.lower(), name.lower()) for kind, name in DIRECTIVE.findall(source)]
    if wrap and not directives and source.strip():
        return f"@startuml\n{source}\n@enduml\n"
    if len(directives) != 2 or directives != [
        ("start", directives[0][1]), ("end", directives[0][1]),
    ]:
        raise DiagramError(f"{location}: expected one diagram with a matching @start…/@end… pair")
    return source + "\n"


def read_text(path):
    return path.read_bytes().decode("utf-8")


def publish(path, data):
    path = path.resolve()
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    staged = NamedTemporaryFile(dir=path.parent, prefix=".plantuml-", delete=False)
    temporary = Path(staged.name)
    try:
        with staged:
            staged.write(data)
        if mode is not None:
            temporary.chmod(mode)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read_diagram(path):
    return Diagram(str(path), path.stem, diagram_source(path, read_text(path)))


def local_diagram(document, target):
    try:
        parsed = urlsplit(target)
    except ValueError:
        return None
    if parsed.scheme or parsed.netloc or target.startswith("//"):
        return None
    path = Path(unquote(parsed.path))
    if path.suffix.lower() != ".puml" or path.is_absolute() or parsed.query or parsed.fragment:
        return None
    return document.parent / path


def markdown_diagrams(document, text):
    occurrences = []
    links = {}
    fence = None
    body = []
    position = 0
    ordinal = 0
    for line_number, line in enumerate(text.splitlines(keepends=True), 1):
        start = position
        position += len(line)
        if fence:
            marker, language, opening, opening_line = fence
            closing = re.fullmatch(r" {0,3}" + marker[0] + r"{%d,}[ \t]*" % len(marker),
                                   line.rstrip("\r\n"))
            if not closing:
                if language:
                    body.append(line)
                continue
            if language:
                ordinal += 1
                location = f"{document}:{opening_line}"
                stem = f"{document.stem}-{ordinal:02d}"
                source = diagram_source(location, "".join(body), wrap=True)
                trailing = line[len(line.rstrip("\r\n")):]
                occurrences.append(Occurrence(Diagram(location, stem, source),
                                              opening, position, stem, trailing))
            fence, body = None, []
            continue
        opened = FENCE.match(line)
        if opened:
            marker, info = opened.group("marker", "info")
            if marker[0] != "`" or "`" not in info:
                language = info.strip().split(maxsplit=1)
                plantuml = bool(language and language[0].lower() in {"plantuml", "puml"})
                fence = (marker, plantuml, start, line_number)
                continue
        if line.startswith(("    ", "\t")):
            continue
        for match in INLINE.finditer(line):
            if match["ticks"]:
                continue
            path = local_diagram(document, match["angle"] or match["bare"])
            if path is None:
                continue
            key = path.resolve()
            if key not in links:
                try:
                    links[key] = read_diagram(path)
                except (OSError, UnicodeError) as exc:
                    raise DiagramError(f"{document}:{line_number}: {exc}") from exc
            occurrences.append(Occurrence(links[key], start + match.start(),
                                          start + match.end(), match["label"]))
    if fence and fence[1]:
        raise DiagramError(f"{document}:{fence[3]}: unclosed PlantUML fence")
    return occurrences


def run_diagram(selected, diagram, fmt):
    args = [*selected.command, "-charset", "UTF-8"]
    args += ["-failfast2", f"-t{fmt}", "-pipe"] if fmt else ["-syntax"]
    try:
        result = invoke(args, diagram.source.encode("utf-8"), selected.env)
    except subprocess.TimeoutExpired as exc:
        raise DiagramError(f"{diagram.location}: [timeout] PlantUML exceeded {TIMEOUT}s") from exc
    except OSError as exc:
        raise DiagramError(f"{diagram.location}: [launch] {exc}") from exc
    diagnostic = result.stderr.decode("utf-8", "replace").strip()
    if not fmt:
        status = result.stdout.decode("utf-8", "replace").strip()
        diagnostic = "\n".join(filter(None, (diagnostic, status)))
        success = bool(status) and not re.search(r"^ERROR\s*$", status, re.MULTILINE)
    elif fmt == "png":
        success = result.stdout.startswith(PNG_SIGNATURE)
    else:
        success = bool(re.match(rb"\s*(?:<\?xml[^>]*\?>\s*)?<svg\b", result.stdout))
    # Pipe mode can produce an error image as well as a textual error.
    if result.returncode or not success or re.search(r"^ERROR\s*$", diagnostic, re.MULTILINE):
        for pattern, category, hint in ERRORS:
            if re.search(pattern, diagnostic, re.IGNORECASE | re.MULTILINE):
                break
        else:
            category, hint = "renderer", "Run check and inspect the PlantUML output."
        detail = diagnostic or f"exit {result.returncode}, missing expected PlantUML output"
        raise DiagramError(f"{diagram.location}: [{category}] {detail}\n{hint}")
    return result.stdout


def render(diagrams, directory, fmt):
    outputs = {}
    reserved = set()
    for diagram in diagrams:
        target = directory / f"{diagram.stem}.{fmt}"
        if target in reserved:
            raise DiagramError(f"output name collision at {target}; use distinct source names")
        outputs[diagram] = target
        reserved.add(target)
    if diagrams:
        command = plantuml_command()
        images = [run_diagram(command, diagram, fmt) for diagram in diagrams]
        directory.mkdir(parents=True, exist_ok=True)
        for target, image in zip(outputs.values(), images):
            publish(target, image)
            print(target)
    return outputs


def render_inputs(paths):
    inputs = []
    for path in paths:
        if path.is_dir():
            sources = sorted(item for item in path.iterdir()
                             if item.is_file() and item.suffix.lower() == ".puml")
            if not sources:
                raise DiagramError(f"{path}: no .puml files")
            inputs.extend(sources)
        elif path.suffix.lower() == ".puml":
            inputs.append(path)
        else:
            raise DiagramError(f"{path}: expected a .puml file or a directory")
    return [read_diagram(path) for path in inputs]


def markdown(args):
    document = args.document
    text = read_text(document)
    occurrences = markdown_diagrams(document, text)
    diagrams = list(dict.fromkeys(item.diagram for item in occurrences))
    if args.validate:
        if diagrams:
            command = plantuml_command()
            for diagram in diagrams:
                run_diagram(command, diagram, None)
        print(f"{document}: validated {len(diagrams)} diagram(s)")
        return
    directory = args.output_dir or document.parent / "diagrams"
    outputs = render(diagrams, directory, args.format)
    if args.replace and occurrences:
        parts = []
        cursor = 0
        for item in occurrences:
            relative = os.path.relpath(outputs[item.diagram], document.parent)
            url = quote(Path(relative).as_posix())
            parts.extend((text[cursor:item.start], f"![{item.label}](<{url}>){item.trailing}"))
            cursor = item.end
        parts.append(text[cursor:])
        publish(document, "".join(parts).encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("check", help="check Java, Graphviz, and PlantUML offline")
    actions.add_parser("prepare", help="check dependencies and install PlantUML if missing")
    files = actions.add_parser("render", help="render .puml files or directories")
    files.add_argument("paths", nargs="+", type=Path)
    md = actions.add_parser("markdown", help="process PlantUML fences and local links")
    md.add_argument("document", type=Path)
    mode = md.add_mutually_exclusive_group()
    mode.add_argument("--validate", action="store_true", help="check syntax without writes")
    mode.add_argument("--replace", action="store_true", help="replace source with image links")
    for action in (files, md):
        action.add_argument("--format", choices=("png", "svg"), default="png")
        action.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    try:
        if args.action in ("check", "prepare"):
            return check(prepare=args.action == "prepare")
        if args.action == "render":
            render(render_inputs(args.paths), args.output_dir or Path("diagrams"), args.format)
        else:
            markdown(args)
    except (DiagramError, OSError, UnicodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
