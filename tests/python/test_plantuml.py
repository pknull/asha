"""Exercise PlantUML installation and rendering without requiring network access."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree


CLI = (
    Path(__file__).resolve().parents[2]
    / "plugins/code/skills/plantuml/scripts/plantuml_cli.py"
)
with patch.object(sys, "path", [str(CLI.parent), *sys.path]):
    import plantuml_cli

STUB = r"""
import json
import os
import sys

args = sys.argv[1:]
if args == ["-version"] or args == ["-V"]:
    print(f"stub {os.path.basename(sys.argv[0])} 1.0")
    sys.exit()
source = sys.stdin.buffer.read().decode()
with open(os.environ["CALL_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps([args, source, os.environ["PLANTUML_SECURITY_PROFILE"]]) + "\n")
if "-version" in args:
    print("stub PlantUML jar")
elif "broken" in source:
    if "-syntax" in args:
        print("ERROR\n2\nSyntax Error?")
    else:
        print("ERROR\n2\nSyntax Error?", file=sys.stderr)
        sys.exit(1)
elif "missing-dot" in source:
    print("Cannot find Graphviz dot executable", file=sys.stderr)
    sys.exit(1)
elif "-syntax" in args:
    print("SEQUENCE")
elif "-tsvg" in args:
    print('<svg xmlns="http://www.w3.org/2000/svg"/>')
elif "-tpng" in args:
    sys.stdout.buffer.write(b"\x89PNG\r\n\x1a\n")
else:
    sys.exit(9)
"""


class PlantUMLCLI(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.calls = self.root / "calls.jsonl"
        self.env = {
            "HOME": str(self.root),
            "PATH": str(self.bin),
            "CALL_LOG": str(self.calls),
            "PLANTUML_SECURITY_PROFILE": "UNSECURE",
        }
        for name in ("plantuml", "java", "dot"):
            executable = self.bin / name
            executable.write_text(f"#!{sys.executable}\n{STUB}", encoding="utf-8")
            executable.chmod(0o700)

    def run_cli(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(source.encode())
        return path

    def log(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def test_check_reports_command_and_each_missing_dependency(self):
        output = self.run_cli("check").stdout
        for expected in ("Java", "Graphviz", "PlantUML", str(self.bin / "plantuml")):
            self.assertIn(expected, output)
        with patch.object(plantuml_cli.shutil, "which", return_value=None), \
                patch.object(plantuml_cli, "SYSTEM_JAVA", self.root / "no-java"), \
                patch.object(plantuml_cli, "jar_locations", return_value=()), \
                patch.dict(os.environ, self.env, clear=True), \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(plantuml_cli.check(), 1)
        for dependency in ("Java", "Graphviz", "PlantUML"):
            self.assertIn(f"{dependency}: missing", output.getvalue())

    def test_explicit_and_common_jar_detection(self):
        jar = self.write("bundles/local diagrams.jar", "")
        self.env["PLANTUML_JAR"] = str(jar)
        self.assertIn("stub plantuml 1.0", self.run_cli("prepare").stdout)
        self.assertFalse(self.calls.exists())
        (self.bin / "plantuml").unlink()
        self.assertIn(str(jar), self.run_cli("check").stdout)
        args, _, profile = self.log()[0]
        self.assertEqual(args, ["-Djava.awt.headless=true", "-DPLANTUML_SECURITY_PROFILE=SANDBOX",
                                "-jar", str(jar), "-version"])
        self.assertEqual(profile, "SANDBOX")
        common = self.write(".local/share/plantuml/plantuml.jar", "")
        self.assertIn(str(jar), self.run_cli("check").stdout)
        self.env["PLANTUML_JAR"] = "missing.jar"
        result = self.run_cli("check")
        self.assertIn("PLANTUML_JAR", result.stderr)
        self.assertIn(str(common), result.stdout)

    def test_failed_path_java_is_reported_and_java_home_renders(self):
        (self.bin / "plantuml").unlink()
        java = self.bin / "java"
        fallback = self.write("jdk/bin/java", java.read_text())
        fallback.chmod(0o700)
        java.write_text(
            f"#!{sys.executable}\nimport sys\nsys.exit('No version is set for command java')\n"
        )
        self.env["JAVA_HOME"] = str(fallback.parent.parent)
        self.env["PLANTUML_JAR"] = str(self.write("plantuml.jar", ""))
        self.write("diagram.puml", "@startuml\nA -> B\n@enduml\n")
        result = self.run_cli("render", "diagram.puml")
        self.assertIn("No version is set for command java", result.stderr)
        self.assertIn(f"using fallback {fallback}", result.stderr)
        self.assertTrue((self.root / "diagrams/diagram.png").is_file())

    def test_batch_render_uses_pipe_format_utf8_and_output_directory(self):
        source = "@startuml\nA -> B: café\n@enduml\n"
        self.write("inputs/first diagram.puml", source)
        self.write("inputs/second.puml", source)
        self.write("inputs/ignore.txt", "broken")
        self.run_cli("render", "inputs", "--format", "svg", "--output-dir", "out here")
        self.assertEqual(
            sorted(path.name for path in (self.root / "out here").iterdir()),
            ["first diagram.svg", "second.svg"],
        )
        for args, body, profile in self.log():
            self.assertEqual(args, ["-charset", "UTF-8", "-failfast2", "-tsvg", "-pipe"])
            self.assertEqual(body, source)
            self.assertEqual(profile, "SANDBOX")
        self.run_cli("render", "inputs/second.puml")
        self.assertTrue((self.root / "diagrams/second.png").read_bytes().startswith(b"\x89PNG"))

    def test_markdown_extracts_fences_and_local_links_without_editing_by_default(self):
        self.write("notes/maps/site plan.puml", "@startmindmap\n* Site\n@endmindmap\n")
        source = (
            "# Notes\r\n\r\n"
            "````markdown\r\n```plantuml\r\nbroken\r\n```\r\n````\r\n"
            "~~~puml\r\nA -> B\r\n~~~~\r\n"
            "```plantuml\r\n@startuml\r\nB -> A\r\n@enduml\r\n```\r\n"
            '[Site](maps/site%20plan.puml) and [Again](<maps/site plan.puml> "plan")\r\n'
            "`[example](missing.puml)` and [Remote](https://example.invalid/broken.puml)\r\n"
        )
        md = self.write("notes/system.md", source)
        self.run_cli("markdown", str(md))
        self.assertEqual(md.read_bytes(), source.encode())
        self.assertEqual(len(self.log()), 3)
        self.assertEqual(self.log()[0][1], "@startuml\nA -> B\n@enduml\n")
        self.assertTrue(self.log()[2][1].startswith("@startmindmap"))
        self.run_cli("markdown", str(md), "--format", "svg", "--output-dir", "out dir", "--replace")
        revised = md.read_bytes().decode()
        self.assertIn("![system-01](<../out%20dir/system-01.svg>)\r\n", revised)
        self.assertIn("![system-02](<../out%20dir/system-02.svg>)\r\n", revised)
        self.assertIn("![Site](<../out%20dir/site%20plan.svg>)", revised)
        self.assertIn("![Again](<../out%20dir/site%20plan.svg>)", revised)
        self.assertIn("```plantuml\r\nbroken\r\n", revised)
        self.assertIn("`[example](missing.puml)`", revised)
        self.assertIn("[Remote](https://example.invalid/broken.puml)", revised)

    def test_validate_checks_fences_and_links_without_writes_and_propagates_diagnostics(self):
        self.write("flow.puml", "@startuml\nA -> B\n@enduml\n")
        md = self.write("guide.md", "```puml\nA -> B\n```\n[Flow](flow.puml)\n")
        self.run_cli("markdown", str(md), "--validate", "--output-dir", "never")
        self.assertEqual(len(self.log()), 2)
        self.assertTrue(all(args == ["-charset", "UTF-8", "-syntax"] for args, _, _ in self.log()))
        self.assertFalse((self.root / "never").exists())
        bad = "```plantuml\nbroken\n```\n"
        md = self.write("guide.md", bad)
        error = self.run_cli("markdown", str(md), "--validate", expected=1).stderr
        self.assertIn("guide.md:1", error)
        self.assertIn("[syntax]", error)
        self.assertIn("Syntax Error?", error)
        self.assertEqual(md.read_bytes(), bad.encode())
        self.assertFalse((self.root / "diagrams").exists())
        self.run_cli("markdown", str(md), "--validate", "--replace", expected=2)

    def test_render_error_mapping_and_failed_replacement(self):
        md = self.write("guide.md", "```plantuml\nA -> B\n```\n~~~puml\nmissing-dot\n~~~\n")
        original = md.read_bytes()
        err = self.run_cli("markdown", str(md), "--replace", expected=1).stderr
        self.assertIn("[graphviz]", err)
        self.assertIn("Cannot find Graphviz", err)
        self.assertEqual(md.read_bytes(), original)
        self.assertFalse((self.root / "diagrams").exists())

    def test_replacing_markdown_preserves_file_permissions(self):
        md = self.write("shared.md", "```puml\nA -> B\n```\n")
        md.chmod(0o640)
        self.run_cli("markdown", str(md), "--replace")
        self.assertEqual(md.stat().st_mode & 0o777, 0o640)
        self.assertIn("diagrams/shared-01.png", md.read_text())

    def test_batch_collision_and_multiple_diagrams_are_reported(self):
        diagram = "@startuml\nA -> B\n@enduml\n"
        self.write("one/same.puml", diagram)
        self.write("two/same.puml", diagram)
        error = self.run_cli("render", "one", "two", expected=1).stderr
        self.assertIn("same.png", error)
        self.assertIn("collision", error.lower())
        self.write("two/two.puml", diagram * 2)
        error = self.run_cli("render", "two/two.puml", expected=1).stderr
        self.assertIn("one diagram", error)
        self.assertFalse(self.calls.exists())


class PlantUMLFetch(unittest.TestCase):
    payload = b"new PlantUML jar"
    filename = "plantuml-1.2026.10.jar"
    download = f"{plantuml_cli.RELEASE_DOWNLOAD}/v1.2026.10/{filename}"

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.cache = self.home / ".local/share/plantuml"

    def stub_network(self, payload, digest=None):
        release = {
            "tag_name": "v1.2026.10",
            "assets": [
                {"name": "plantuml-mit-1.2026.10.jar"},
                {
                    "name": self.filename,
                    "browser_download_url": self.download,
                    "digest": digest or "sha256:" + hashlib.sha256(self.payload).hexdigest(),
                },
            ],
        }

        def download(url, *, timeout):
            if getattr(url, "full_url", url) == plantuml_cli.RELEASE_API:
                return io.BytesIO(json.dumps(release).encode())
            self.assertEqual(url, self.download)
            return payload

        return patch.object(plantuml_cli, "urlopen", side_effect=download)

    def test_prepare_installs_release_with_matching_digest_and_cleans_staging(self):
        with self.stub_network(io.BytesIO(self.payload)) as network, \
                patch.object(plantuml_cli, "find_java", return_value=("java", "stub Java")), \
                patch.object(plantuml_cli, "jar_locations", return_value=(self.cache / "plantuml.jar",)), \
                patch.object(Path, "home", return_value=self.home), \
                patch.object(plantuml_cli, "project_pin", return_value=None), \
                patch.object(plantuml_cli, "homebrew", return_value=None), \
                patch.object(plantuml_cli.shutil, "which", return_value=None), \
                patch.dict(os.environ, {"PLANTUML_JAR": ""}), \
                patch.object(plantuml_cli, "version_line", return_value="PlantUML version 1.2026.10"), \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(plantuml_cli.check(), 1)
            network.assert_not_called()
            self.assertEqual(plantuml_cli.check(prepare=True), 0)
            self.assertEqual(network.call_count, 2)
        self.assertIn("official GitHub release jar", output.getvalue())
        self.assertIn("PlantUML version 1.2026.10", output.getvalue())
        self.assertEqual((self.cache / self.filename).read_bytes(), self.payload)
        self.assertEqual((self.cache / "plantuml.jar").readlink(), Path(self.filename))
        self.assertEqual(sorted(path.name for path in self.cache.iterdir()),
                         sorted((self.filename, "plantuml.jar")))

    def test_digest_mismatch_refuses_install_and_cleans_staging(self):
        self.cache.mkdir(parents=True)
        versioned = self.cache / self.filename
        versioned.write_bytes(b"existing verified jar")
        current = self.cache / "plantuml.jar"
        current.symlink_to(self.filename)
        with self.stub_network(io.BytesIO(b"altered jar")) as network:
            with self.assertRaisesRegex(plantuml_cli.DiagramError, "SHA-256 mismatch"):
                plantuml_cli.fetch_release(self.cache)
            self.assertEqual(network.call_count, 2)
        self.assertEqual(current.readlink(), Path(self.filename))
        self.assertEqual(current.read_bytes(), b"existing verified jar")
        self.assertEqual(set(self.cache.iterdir()), {versioned, current})

    def test_interrupted_download_cleans_staging(self):
        class Interrupted(io.BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise OSError("connection lost")
                return super().read(size)

        with self.stub_network(Interrupted(self.payload)):
            with self.assertRaisesRegex(OSError, "connection lost"):
                plantuml_cli.fetch_release(self.cache)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_missing_digest_refuses_before_download(self):
        with self.stub_network(io.BytesIO(self.payload), digest="sha1:1234") as network:
            with self.assertRaisesRegex(plantuml_cli.DiagramError, "did not publish a SHA-256"):
                plantuml_cli.fetch_release(self.cache)
            self.assertEqual(network.call_count, 1)
        self.assertFalse(self.cache.exists())


class PlantUMLInstallPolicy(unittest.TestCase):
    @patch.object(plantuml_cli, "fetch_release")
    @patch.object(plantuml_cli, "homebrew", return_value="/opt/homebrew/bin/brew")
    @patch.object(plantuml_cli, "project_pin", return_value=("1.2026.10", Path(".tool-versions")))
    @patch.object(plantuml_cli, "install_command", side_effect=["java\nplantuml\n", ""])
    @patch.object(plantuml_cli, "version_line", return_value="PlantUML version 1.2026.10")
    def test_existing_asdf_plugin_installs_the_repository_pin(self, probe, install, pin, brew, fetch):
        with patch.object(plantuml_cli.shutil, "which", return_value="/tools/asdf"):
            selected = plantuml_cli.install_plantuml(None)
        self.assertEqual(selected.command, ["/tools/asdf", "exec", "plantuml"])
        self.assertEqual(selected.env["ASDF_PLANTUML_VERSION"], "1.2026.10")
        self.assertEqual([call.args[0] for call in install.call_args_list], [
            ["/tools/asdf", "plugin", "list"], ["/tools/asdf", "install", "plantuml", "1.2026.10"],
        ])
        brew.assert_not_called()
        fetch.assert_not_called()

    @patch.object(plantuml_cli, "fetch_release")
    @patch.object(plantuml_cli, "homebrew", return_value="/opt/homebrew/bin/brew")
    @patch.object(plantuml_cli, "project_pin", return_value=None)
    @patch.object(plantuml_cli, "install_command", side_effect=["", "/opt/homebrew/opt/plantuml\n"])
    @patch.object(plantuml_cli, "version_line", return_value="PlantUML version 1.2026.10")
    def test_homebrew_installs_formula_before_considering_download(self, probe, install, pin, brew, fetch):
        selected = plantuml_cli.install_plantuml(None)
        self.assertEqual(selected.command, ["/opt/homebrew/opt/plantuml/bin/plantuml"])
        self.assertEqual([call.args[0] for call in install.call_args_list], [
            ["/opt/homebrew/bin/brew", "install", "plantuml"],
            ["/opt/homebrew/bin/brew", "--prefix", "plantuml"],
        ])
        fetch.assert_not_called()


class PlantUMLRealRender(unittest.TestCase):
    def test_sequence_svg_and_png_with_local_jar(self):
        jar = next((path for path in plantuml_cli.jar_locations() if path.is_file()), None)
        if jar is None:
            self.skipTest("no local PlantUML jar (checked PLANTUML_JAR and standard paths)")
        java, _ = plantuml_cli.find_java()
        if java is None:
            self.skipTest("no working Java (checked PATH, JAVA_HOME, and system Java)")

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            source = root / "smoke.puml"
            source.write_text("@startuml\nClient -> Service: Smoke test\n@enduml\n", encoding="utf-8")
            which = plantuml_cli.shutil.which
            with patch.object(plantuml_cli.shutil, "which",
                              side_effect=lambda tool: None if tool == "plantuml" else which(tool)), \
                    patch.dict(os.environ, PLANTUML_JAR=str(jar)):
                for fmt in ("svg", "png"):
                    args = [str(CLI), "render", str(source), "--format", fmt, "--output-dir", str(root)]
                    with patch.object(sys, "argv", args):
                        self.assertEqual(plantuml_cli.main(), 0)
            svg = ElementTree.parse(root / "smoke.svg").getroot()
            self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertIn("Smoke test", "".join(svg.itertext()))
            png = (root / "smoke.png").read_bytes()
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(png), 100)


if __name__ == "__main__":
    unittest.main()
