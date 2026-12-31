"""Unit tests for tools/plasma5.py: Plasma 5 build, import rewrite, metadata, drift guard.

Spec: plasma5-support _spec.md Build, Import table, Symbol table, Drift guard; _dx.md tools/plasma5.py;
_tests.md UT-201..UT-214; US-105, US-106. Runs on synthetic temp trees and on the real repository,
without Docker or Qt.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "plasma5.py"

_spec = importlib.util.spec_from_file_location("plasma5_tool", str(TOOL))
plasma5 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plasma5)

METADATA = {
    "KPackageStructure": "Plasma/Applet",
    "X-Plasma-API-Minimum-Version": "6.0",
    "KPlugin": {"Id": "org.example.synthetic", "Name": "Synthetic", "Version": "9.8.7",
                "Authors": [{"Name": "Someone"}]},
}

MAIN_P6 = """\
import QtQuick
import org.kde.plasma.plasmoid
import org.kde.plasma.plasma5support as P5Support

PlasmoidItem {
    P5Support.DataSource { engine: "executable" }
}
"""

MAIN_VARIANT = """\
import QtQuick
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore

Item {
    // Plasma 5 variant: the symbol table must not touch this file
    property int r: Kirigami.Units.cornerRadius
    PlasmaCore.DataSource { engine: "executable" }
}
"""

ITEM_ROW = """\
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

Rectangle {
    radius: Kirigami.Units.cornerRadius
}
"""

LABELS_JS = """\
.pragma library
.import "command.js" as Command

function hello() { return Command.name(); }
"""

TEST_QML = """\
import QtQuick
import QtTest

import "../../contents/ui/filters.js" as Filters
import "../../contents/ui/labels.js" as Labels

TestCase { name: "Synthetic" }
"""


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_digest(path):
    """One hash over every file path and content under path (missing path -> None)."""
    path = Path(path)
    if not path.exists():
        return None
    digest = hashlib.sha256()
    for file in sorted(p for p in path.rglob("*") if p.is_file()):
        digest.update(file.relative_to(path).as_posix().encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


class SyntheticTree:
    """A small repository with its own copy of tools/plasma5.py."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="plasma5-test-")
        self.root = Path(self.tmp) / "repo"
        files = {
            "metadata.json": json.dumps(METADATA, indent=4) + "\n",
            "LICENSE": "GPL\n",
            "contents/ui/main.qml": MAIN_P6,
            "contents/ui/ItemRow.qml": ITEM_ROW,
            "contents/ui/labels.js": LABELS_JS,
            "contents/ui/command.js": ".pragma library\nfunction name() { return 'x'; }\n",
            "contents/ui/filters.js": ".pragma library\nfunction all() { return []; }\n",
            "contents/config/config.qml": "import QtQuick\nimport org.kde.plasma.configuration\n\nConfigModel {}\n",
            "contents/code/radar.py": "print('radar')\n",
            "contents/code/radar/__init__.py": "",
            "contents/code/radar/query.graphql": "query { viewer { login } }\n",
            "contents/code/radar/__pycache__/poller.cpython-311.pyc": "junk",
            "contents/code/radar/stray.pyc": "junk",
            "plasma5/contents/ui/main.qml": MAIN_VARIANT,
            "tests/qml/tst_synthetic.qml": TEST_QML,
        }
        for rel, text in files.items():
            self.write(rel, text)
        (self.root / "tools").mkdir()
        shutil.copy2(str(TOOL), str(self.root / "tools" / "plasma5.py"))
        self.set_manifest({"contents/ui/main.qml": {"base_sha256": sha256(self.root / "contents/ui/main.qml")}})

    def path(self, rel):
        return self.root / rel

    def write(self, rel, text):
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def read(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def set_manifest(self, data):
        self.write("plasma5/overlay.json", json.dumps(data, indent=2) + "\n")

    def manifest(self):
        return json.loads(self.read("plasma5/overlay.json"))

    def run(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(self.root / "tools" / "plasma5.py")] + list(args),
                              cwd=str(cwd or self.root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=60)

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class ToolTestCase(unittest.TestCase):
    def tree(self):
        tree = SyntheticTree()
        self.addCleanup(tree.cleanup)
        return tree

    def assertExit(self, result, code):
        self.assertEqual(result.returncode, code,
                         "exit %s, expected %s\nstdout:\n%s\nstderr:\n%s"
                         % (result.returncode, code, result.stdout, result.stderr))


class ImportRewriteTests(unittest.TestCase):
    def rewrite(self, text, js=False):
        return plasma5.rewrite_imports(text, "contents/ui/X.qml", js=js)

    def test_ut201_every_table_entry_gets_its_version_and_keeps_alias(self):
        """UT-201: each unversioned module in the import table gets its Plasma 5 import; `as Alias` kept."""
        for module, target in plasma5.IMPORT_TABLE.items():
            if target is None:
                continue
            with self.subTest(module=module):
                self.assertEqual(self.rewrite("import %s\n" % module), ("import %s\n" % target, []))
                self.assertEqual(self.rewrite("import %s as Alias\n" % module),
                                 ("import %s as Alias\n" % target, []))
                self.assertEqual(self.rewrite(".import %s as Alias\n" % module, js=True),
                                 (".import %s as Alias\n" % target, []))
        self.assertEqual(self.rewrite("import org.kde.kirigami as Kirigami\n"),
                         ("import org.kde.kirigami 2.20 as Kirigami\n", []))
        self.assertEqual(self.rewrite("import org.kde.kcmutils as KCM\n"), ("import org.kde.kcm 1.6 as KCM\n", []))

    def test_ut201_import_table_matches_spec(self):
        """UT-201: the import table is the spec's table (versions verified on Debian 12)."""
        expected = {
            "QtQuick": "QtQuick 2.15", "QtQuick.Layouts": "QtQuick.Layouts 1.15",
            "QtQuick.Controls": "QtQuick.Controls 2.15", "QtQuick.Window": "QtQuick.Window 2.15",
            "QtQuick.Shapes": "QtQuick.Shapes 1.15", "QtQuick.Dialogs": "QtQuick.Dialogs 1.3",
            "QtTest": "QtTest 1.15", "org.kde.kirigami": "org.kde.kirigami 2.20",
            "org.kde.plasma.plasmoid": "org.kde.plasma.plasmoid 2.0", "org.kde.plasma.core": "org.kde.plasma.core 2.0",
            "org.kde.plasma.components": "org.kde.plasma.components 3.0",
            "org.kde.plasma.extras": "org.kde.plasma.extras 2.0",
            "org.kde.plasma.workspace.components": "org.kde.plasma.workspace.components 2.0",
            "org.kde.plasma.configuration": "org.kde.plasma.configuration 2.0",
            "org.kde.kquickcontrolsaddons": "org.kde.kquickcontrolsaddons 2.0",
            "org.kde.kcmutils": "org.kde.kcm 1.6", "org.kde.notification": "org.kde.notification 1.0",
            "org.kde.plasma.plasma5support": None, "org.kde.ksvg": None,
        }
        self.assertEqual(plasma5.IMPORT_TABLE, expected)

    def test_ut201_whitespace_semicolon_comment_and_crlf_kept(self):
        """UT-201: indentation, a trailing `;`, a trailing comment and CRLF line ends survive the rewrite."""
        self.assertEqual(self.rewrite("  import QtQuick.Layouts as L ; // layouts\r\n"),
                         ("  import QtQuick.Layouts 1.15 as L ; // layouts\r\n", []))
        self.assertEqual(self.rewrite("import QtQuick"), ("import QtQuick 2.15", []))

    def test_ut202_versioned_relative_and_non_import_lines_untouched(self):
        """UT-202: imports that carry a version, relative imports and other lines are left alone."""
        source = textwrap.dedent("""\
            import QtQuick 2.15
            import org.kde.plasma.core 2.0 as PlasmaCore
            import org.kde.foo 1.0
            import "labels.js" as Labels
            import "."
            import "../../contents/ui/filters.js" as Filters
            Item {
                property string s: "import QtQuick"
                // import org.kde.foo
            }
            """)
        self.assertEqual(self.rewrite(source), (source, []))
        js = '.pragma library\n.import "command.js" as Command\n.import QtQuick.LocalStorage 2.0 as Sql\n'
        self.assertEqual(self.rewrite(js, js=True), (js, []))

    def test_ut203_unknown_import_names_file_and_line(self):
        """UT-203 (unit): an unversioned module missing from the table is reported with file:line."""
        _text, errors = plasma5.rewrite_imports("import QtQuick\n\n\nimport org.kde.foo as Foo\n", "contents/ui/Bar.qml")
        self.assertEqual(errors, ["unknown import 'org.kde.foo' at contents/ui/Bar.qml:4 "
                                  "(add it to the import table or give the file a variant)"])

    def test_ut204_no_equivalent_modules_are_reported(self):
        """UT-204 (unit): plasma5support/ksvg have no Plasma 5 import, with or without a version."""
        for line in ("import org.kde.ksvg as KSvg", "import org.kde.plasma.plasma5support as P5Support",
                     "import org.kde.ksvg 1.0 as KSvg"):
            with self.subTest(line=line):
                _text, errors = plasma5.rewrite_imports(line + "\n", "contents/ui/S.qml")
                self.assertEqual(len(errors), 1)
                self.assertIn("has no Plasma 5 equivalent", errors[0])
                self.assertIn("contents/ui/S.qml:1", errors[0])

    def test_qt6_versioned_import_names_file_and_line(self):
        """R1-005: an explicit version Qt 5 cannot have (major >= 6, or above the table's) -> file:line."""
        for line, shown in (("import QtQuick.Controls 6.5", "QtQuick.Controls 6.5"),
                            ("import org.kde.foo 6.0 as Foo", "org.kde.foo 6.0"),
                            ("import QtQuick 2.16", "QtQuick 2.16"),
                            ("import org.kde.kirigami 2.21 as Kirigami", "org.kde.kirigami 2.21")):
            with self.subTest(line=line):
                text, errors = plasma5.rewrite_imports("// x\n" + line + "\n", "contents/ui/S.qml")
                self.assertEqual(text, "// x\n" + line + "\n")
                self.assertEqual(errors, ["import '%s' at contents/ui/S.qml:2 has no Plasma 5 version (drop the "
                                          "version to use the import table, or give the file a variant in plasma5/)"
                                          % shown])
        js = '.pragma library\n.import QtQuick.LocalStorage 6.2 as Sql\n'
        _text, errors = plasma5.rewrite_imports(js, "contents/ui/s.js", js=True)
        self.assertEqual(len(errors), 1)
        self.assertIn("'QtQuick.LocalStorage 6.2' at contents/ui/s.js:2", errors[0])

    def test_qt5_versioned_imports_still_pass(self):
        """R1-005 / UT-202: Qt 5 versions at or below the table's, and modules outside it, stay accepted."""
        source = ("import QtQuick 2.15\nimport QtQuick 2.0\nimport QtQuick.Dialogs 1.3\n"
                  "import org.kde.plasma.components 2.0 as PlasmaComponents2\nimport Qt.labs.platform 1.1\n"
                  "import org.kde.kcmutils 1.0\nimport org.kde.foo 5.9\n")
        self.assertEqual(self.rewrite(source), (source, []))

    def test_unparsed_import_line_fails(self):
        """An import line the script cannot read fails instead of passing through silently."""
        _text, errors = plasma5.rewrite_imports("import QtQuick 2 15 as\n", "contents/ui/S.qml")
        self.assertEqual(errors, ["cannot parse import 'QtQuick 2 15 as' at contents/ui/S.qml:1"])


class BuildTests(ToolTestCase):
    def test_qt6_versioned_import_fails_the_build(self):
        """R1-005: `import QtQuick.Controls 6.5` in a shared file -> exit 1 with file:line; no package."""
        tree = self.tree()
        tree.write("contents/ui/Bar.qml", "import QtQuick\nimport QtQuick.Controls 6.5 as QQC2\n\nItem {}\n")
        result = tree.run("build")
        self.assertExit(result, 1)
        self.assertIn("plasma5: import 'QtQuick.Controls 6.5' at contents/ui/Bar.qml:2 has no Plasma 5 version",
                      result.stderr)
        self.assertFalse(tree.path("build/plasma5").exists())

    def test_ut203_unknown_import_fails_the_build(self):
        """UT-203: `import org.kde.foo` in a synthetic file -> exit 1, message names file:line; no package."""
        tree = self.tree()
        tree.write("contents/ui/Bar.qml", "import QtQuick\n// a\n// b\nimport org.kde.foo\n\nItem {}\n")
        result = tree.run("build")
        self.assertExit(result, 1)
        self.assertIn("plasma5: unknown import 'org.kde.foo' at contents/ui/Bar.qml:4 "
                      "(add it to the import table or give the file a variant)", result.stderr)
        self.assertFalse(tree.path("build/plasma5").exists())

    def test_ut204_ksvg_in_non_variant_file_fails(self):
        """UT-204: a non-variant file importing org.kde.ksvg -> exit 1; the variant's base may import it."""
        tree = self.tree()
        self.assertExit(tree.run("build"), 0)   # main.qml imports plasma5support but has a variant
        tree.write("contents/ui/SectionHeader.qml", "import QtQuick\nimport org.kde.ksvg as KSvg\n\nItem {}\n")
        result = tree.run("build")
        self.assertExit(result, 1)
        self.assertIn("plasma5: import 'org.kde.ksvg' at contents/ui/SectionHeader.qml:2 has no Plasma 5 "
                      "equivalent (give the file a variant in plasma5/)", result.stderr)

    def test_ut205_variant_replaces_the_copied_file(self):
        """UT-205: built ui/main.qml equals plasma5/contents/ui/main.qml after the import rewrite."""
        tree = self.tree()
        self.assertExit(tree.run("build"), 0)
        expected, errors = plasma5.rewrite_imports(MAIN_VARIANT, "contents/ui/main.qml")
        self.assertEqual(errors, [])
        self.assertEqual(tree.read("build/plasma5/contents/ui/main.qml"), expected)
        self.assertIn("import org.kde.plasma.core 2.0 as PlasmaCore", expected)

    def test_ut206_manifest_entry_without_variant_file_fails(self):
        """UT-206: a manifest entry whose variant file is missing -> check and build exit 1."""
        tree = self.tree()
        tree.path("plasma5/contents/ui/main.qml").unlink()
        for command in ("check", "build"):
            with self.subTest(command=command):
                result = tree.run(command)
                self.assertExit(result, 1)
                self.assertIn("plasma5: manifest entry contents/ui/main.qml has no variant file "
                              "plasma5/contents/ui/main.qml", result.stderr)

    def test_ut206_variant_file_without_manifest_entry_fails(self):
        """UT-206: a variant file with no manifest entry -> check and build exit 1."""
        tree = self.tree()
        tree.write("plasma5/contents/ui/ItemRow.qml", ITEM_ROW)
        for command in ("check", "build"):
            with self.subTest(command=command):
                result = tree.run(command)
                self.assertExit(result, 1)
                self.assertIn("plasma5: variant plasma5/contents/ui/ItemRow.qml has no entry in "
                              "plasma5/overlay.json", result.stderr)

    def test_ut206_manifest_entry_without_base_file_fails(self):
        """UT-206 / drift guard: an entry whose Plasma 6 file is gone -> exit 1."""
        tree = self.tree()
        tree.path("contents/ui/main.qml").unlink()
        result = tree.run("check")
        self.assertExit(result, 1)
        self.assertIn("manifest entry contents/ui/main.qml: the Plasma 6 file is missing", result.stderr)

    def test_malformed_manifest_fails(self):
        """A manifest that is not JSON, or an entry without a valid hash or path -> exit 1."""
        tree = self.tree()
        cases = {
            "not json": "{",
            "bad hash": json.dumps({"contents/ui/main.qml": {"base_sha256": "abc"}}),
            "bad path": json.dumps({"../x.qml": {"base_sha256": "0" * 64}}),
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                tree.write("plasma5/overlay.json", text)
                self.assertExit(tree.run("check"), 1)

    def test_ut207_symbol_table_applies_to_non_variant_files_only(self):
        """UT-207: Kirigami.Units.cornerRadius replaced in ItemRow.qml, not in the variant; no warning."""
        tree = self.tree()
        result = tree.run("build")
        self.assertExit(result, 0)
        row = tree.read("build/plasma5/contents/ui/ItemRow.qml")
        self.assertIn("radius: Kirigami.Units.smallSpacing", row)
        self.assertNotIn("cornerRadius", row)
        self.assertIn("Kirigami.Units.cornerRadius", tree.read("build/plasma5/contents/ui/main.qml"))
        self.assertNotIn("warning", result.stderr)

    def test_ut207_unused_symbol_entry_warns(self):
        """UT-207: a symbol table entry that matches nothing -> warning line, build still succeeds."""
        tree = self.tree()
        tree.write("contents/ui/ItemRow.qml", ITEM_ROW.replace("Kirigami.Units.cornerRadius", "4"))
        result = tree.run("build")
        self.assertExit(result, 0)
        self.assertIn("plasma5: warning: symbol table entry 'Kirigami.Units.cornerRadius' matched nothing in "
                      "non-variant files (remove it from the table)", result.stderr)

    def test_ut208_generated_metadata(self):
        """UT-208: no X-Plasma-API-Minimum-Version; X-Plasma-API, MainScript, ServiceTypes; same Id/Version."""
        tree = self.tree()
        self.assertExit(tree.run("build"), 0)
        meta = json.loads(tree.read("build/plasma5/metadata.json"))
        self.assertNotIn("X-Plasma-API-Minimum-Version", meta)
        self.assertEqual(meta["X-Plasma-API"], "declarativeappletscript")
        self.assertEqual(meta["X-Plasma-MainScript"], "ui/main.qml")
        self.assertEqual(meta["KPlugin"]["ServiceTypes"], ["Plasma/Applet"])
        self.assertEqual(meta["KPackageStructure"], "Plasma/Applet")
        self.assertEqual(meta["KPlugin"]["Id"], METADATA["KPlugin"]["Id"])
        self.assertEqual(meta["KPlugin"]["Version"], METADATA["KPlugin"]["Version"])
        expected_plugin = dict(METADATA["KPlugin"], ServiceTypes=["Plasma/Applet"])
        self.assertEqual(meta["KPlugin"], expected_plugin)
        root_meta = json.loads(tree.read("metadata.json"))
        self.assertEqual(root_meta, METADATA)   # the source metadata is not modified

    def test_ut208_real_metadata_generation(self):
        """UT-208: generate_metadata on the real root metadata.json keeps every other key."""
        source = json.loads((ROOT / "metadata.json").read_text(encoding="utf-8"))
        meta = plasma5.generate_metadata(source)
        self.assertNotIn("X-Plasma-API-Minimum-Version", meta)
        for key, value in source.items():
            if key not in ("X-Plasma-API-Minimum-Version", "KPlugin"):
                self.assertEqual(meta[key], value)
        plugin = dict(meta["KPlugin"])
        self.assertEqual(plugin.pop("ServiceTypes"), ["Plasma/Applet"])
        self.assertEqual(plugin, source["KPlugin"])

    def test_ut209_drift_guard_detects_changed_base(self):
        """UT-209: a changed Plasma 6 base file -> check exit 1 with the stale-variant line and hints."""
        tree = self.tree()
        recorded = tree.manifest()["contents/ui/main.qml"]["base_sha256"]
        tree.write("contents/ui/main.qml", MAIN_P6 + "// changed\n")
        current = sha256(tree.path("contents/ui/main.qml"))
        result = tree.run("check")
        self.assertExit(result, 1)
        lines = result.stderr.splitlines()
        self.assertIn("plasma5: stale variant contents/ui/main.qml (recorded %s\u2026, current %s\u2026)"
                      % (recorded[:12], current[:12]), lines)
        self.assertIn("  review: git log -p -- contents/ui/main.qml   update: plasma5/contents/ui/main.qml   "
                      "then: python3 tools/plasma5.py rebase contents/ui/main.qml", lines)
        build = tree.run("build")   # build runs the drift guard first
        self.assertExit(build, 1)
        self.assertIn("stale variant contents/ui/main.qml", build.stderr)
        self.assertFalse(tree.path("build/plasma5").exists())

    def test_ut210_rebase_records_current_hash_then_check_passes(self):
        """UT-210: rebase PATH records the current base hash; check then exits 0."""
        tree = self.tree()
        tree.write("contents/ui/main.qml", MAIN_P6 + "// changed\n")
        self.assertExit(tree.run("check"), 1)
        result = tree.run("rebase", "contents/ui/main.qml")
        self.assertExit(result, 0)
        self.assertEqual(tree.manifest(), {"contents/ui/main.qml": {"base_sha256": sha256(tree.path("contents/ui/main.qml"))}})
        self.assertNotIn("warning", result.stderr)
        self.assertExit(tree.run("check"), 0)

    def test_ut210_rebase_all_warns(self):
        """UT-210: rebase --all records every entry and prints a skip-review warning."""
        tree = self.tree()
        tree.write("contents/ui/main.qml", MAIN_P6 + "// changed\n")
        result = tree.run("rebase", "--all")
        self.assertExit(result, 0)
        self.assertIn("plasma5: warning: rebase --all", result.stderr)
        self.assertIn("without review", result.stderr)
        self.assertExit(tree.run("check"), 0)

    def test_ut210_rebase_adds_entry_for_new_variant_and_rejects_bad_paths(self):
        """UT-210: rebase of a new variant adds its entry; a path with no variant or outside contents/ fails."""
        tree = self.tree()
        tree.write("plasma5/contents/ui/ItemRow.qml", ITEM_ROW)
        self.assertExit(tree.run("check"), 1)
        sub = tree.path("tools")
        self.assertExit(tree.run("rebase", "../contents/ui/ItemRow.qml", cwd=sub), 0)   # relative to cwd
        self.assertEqual(sorted(tree.manifest()), ["contents/ui/ItemRow.qml", "contents/ui/main.qml"])
        self.assertExit(tree.run("check"), 0)
        before = tree.read("plasma5/overlay.json")
        result = tree.run("rebase", "contents/ui/labels.js")
        self.assertExit(result, 1)
        self.assertIn("no variant file plasma5/contents/ui/labels.js", result.stderr)
        self.assertExit(tree.run("rebase", "metadata.json"), 2)
        self.assertEqual(tree.read("plasma5/overlay.json"), before)

    def test_ut211_build_never_writes_outside_output_dir(self):
        """UT-211: contents/, plasma5/ and metadata.json are byte-identical after build and rewrite-tests."""
        tree = self.tree()
        watched = ["contents", "plasma5", "tests", "metadata.json"]
        before = {rel: tree_digest(tree.path(rel)) if tree.path(rel).is_dir() else sha256(tree.path(rel))
                  for rel in watched}
        out = Path(tree.tmp) / "elsewhere" / "pkg"
        self.assertExit(tree.run("build", "--out", str(out)), 0)
        self.assertExit(tree.run("rewrite-tests", "--out", str(Path(tree.tmp) / "tests-out")), 0)
        after = {rel: tree_digest(tree.path(rel)) if tree.path(rel).is_dir() else sha256(tree.path(rel))
                 for rel in watched}
        self.assertEqual(before, after)
        self.assertFalse(tree.path("build").exists())   # --out elsewhere: nothing in the repo's build/
        self.assertEqual(sorted(p.name for p in out.parent.iterdir()), ["pkg"])   # no staging leftovers

    def test_ut212_zip_package_content(self):
        """UT-212: --zip writes build/<id>-<version>-plasma5.plasmoid with the package files only."""
        tree = self.tree()
        result = tree.run("build", "--zip")
        self.assertExit(result, 0)
        archive = tree.path("build/org.example.synthetic-9.8.7-plasma5.plasmoid")
        self.assertTrue(archive.is_file(), result.stdout)
        with zipfile.ZipFile(str(archive)) as handle:
            names = set(handle.namelist())
            self.assertEqual(json.loads(handle.read("metadata.json").decode())["X-Plasma-MainScript"], "ui/main.qml")
        for required in ("metadata.json", "LICENSE", "contents/ui/main.qml", "contents/code/radar.py",
                         "contents/code/radar/query.graphql", "contents/config/config.qml"):
            self.assertIn(required, names)
        for name in names:
            self.assertFalse(name.startswith("tests/") or "/tests/" in name, name)
            self.assertNotIn("__pycache__", name)
            self.assertFalse(name.endswith(".pyc"), name)
            self.assertTrue(name in ("metadata.json", "LICENSE") or name.startswith("contents/"), name)
        self.assertEqual(sorted(p.name for p in tree.path("build").iterdir()),
                         ["org.example.synthetic-9.8.7-plasma5.plasmoid", "plasma5"])

    def test_rebuild_replaces_previous_package(self):
        """A second build replaces the previous package (step 1: clean the output dir)."""
        tree = self.tree()
        self.assertExit(tree.run("build"), 0)
        tree.path("contents/ui/ItemRow.qml").unlink()
        self.assertExit(tree.run("build"), 0)
        self.assertFalse(tree.path("build/plasma5/contents/ui/ItemRow.qml").exists())

    def test_output_dir_safety(self):
        """build refuses to clean a directory it did not write, or one that holds the sources (exit 2)."""
        tree = self.tree()
        foreign = Path(tree.tmp) / "foreign"
        foreign.mkdir()
        (foreign / "notes.txt").write_text("keep me")
        for out in (str(foreign), str(tree.root), str(tree.path("contents/ui")), str(tree.path("plasma5"))):
            with self.subTest(out=out):
                self.assertExit(tree.run("build", "--out", out), 2)
        self.assertEqual((foreign / "notes.txt").read_text(), "keep me")

    def test_usage_errors_exit_2(self):
        """No command, an unknown command, or rebase without PATH/--all -> exit 2."""
        tree = self.tree()
        for args in ((), ("frobnicate",), ("rebase",), ("rebase", "--all", "contents/ui/main.qml"),
                     ("build", "--bogus")):
            with self.subTest(args=args):
                self.assertExit(tree.run(*args), 2)

    def test_ut214_rewrite_tests_points_js_imports_at_built_package(self):
        """UT-214: "../../contents/ui/filters.js" -> path under build/plasma5/contents/ui/; QtTest versioned."""
        tree = self.tree()
        self.assertExit(tree.run("build"), 0)
        result = tree.run("rewrite-tests")
        self.assertExit(result, 0)
        out = tree.path("build/plasma5-tests")
        text = (out / "tst_synthetic.qml").read_text(encoding="utf-8")
        self.assertIn("import QtQuick 2.15\nimport QtTest 1.15\n", text)
        self.assertIn('import "../plasma5/contents/ui/filters.js" as Filters', text)
        self.assertIn('import "../plasma5/contents/ui/labels.js" as Labels', text)
        resolved = (out / "../plasma5/contents/ui/filters.js").resolve()
        self.assertEqual(resolved, tree.path("build/plasma5/contents/ui/filters.js").resolve())
        self.assertTrue(resolved.is_file())

    def test_ut214_rewrite_tests_custom_out(self):
        """UT-214: with --out elsewhere the JS imports still resolve to build/plasma5/contents/ui/."""
        tree = self.tree()
        out = Path(tree.tmp) / "deep" / "qml-tests"
        self.assertExit(tree.run("rewrite-tests", "--out", str(out)), 0)
        text = (out / "tst_synthetic.qml").read_text(encoding="utf-8")
        line = [l for l in text.splitlines() if "filters.js" in l][0]
        rel = line.split('"')[1]
        self.assertEqual(os.path.normpath(str(out / rel)),
                         os.path.normpath(str(tree.path("build/plasma5/contents/ui/filters.js"))))


class RealRepositoryTests(unittest.TestCase):
    def run_tool(self, *args):
        return subprocess.run([sys.executable, str(TOOL)] + list(args), cwd=str(ROOT), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=120)

    def test_ut213_real_repo_builds_clean(self):
        """UT-213: build on the repository -> exit 0, no unknown imports, check passes; sources unchanged.

        Skipped while plasma5/overlay.json is empty (slice S1): the files that need Plasma 5 variants
        (S2) still import org.kde.plasma.plasma5support / org.kde.ksvg, which have no Plasma 5 import.
        Unknown imports or any other failure are never skipped.
        """
        check = self.run_tool("check")
        self.assertEqual(check.returncode, 0, check.stderr)
        tmp = tempfile.mkdtemp(prefix="plasma5-real-")
        self.addCleanup(shutil.rmtree, tmp, True)
        before = (tree_digest(ROOT / "contents"), tree_digest(ROOT / "plasma5"))
        result = self.run_tool("build", "--out", os.path.join(tmp, "plasma5"))
        self.assertEqual(before, (tree_digest(ROOT / "contents"), tree_digest(ROOT / "plasma5")))
        manifest = json.loads((ROOT / "plasma5" / "overlay.json").read_text(encoding="utf-8"))
        errors = [line for line in result.stderr.splitlines() if not line.startswith("plasma5: warning:")]
        if result.returncode == 1 and not manifest and errors \
                and all("has no Plasma 5 equivalent" in line for line in errors):
            self.skipTest("plasma5/overlay.json is empty until the S2 variants land; files without a variant "
                          "still import plasma5support/ksvg:\n" + "\n".join(errors))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("unknown import", result.stderr)
        built = Path(tmp) / "plasma5"
        meta = json.loads((built / "metadata.json").read_text(encoding="utf-8"))
        self.assertNotIn("X-Plasma-API-Minimum-Version", meta)
        for qml in built.rglob("*.qml"):
            for number, line in enumerate(qml.read_text(encoding="utf-8").splitlines(), start=1):
                _new, problem = plasma5.rewrite_import_line(line)
                self.assertIsNone(problem, "%s:%d" % (qml, number))

    def test_real_repo_import_scan_has_no_unknown_modules(self):
        """US-105 AC-2: every module the real Plasma 6 sources and QML tests import is in the import table."""
        unknown = []
        for base in (ROOT / "contents", ROOT / "tests" / "qml"):
            for path in sorted(base.rglob("*")):
                if path.suffix not in (".qml", ".js"):
                    continue
                rel = path.relative_to(ROOT).as_posix()
                _text, errors = plasma5.rewrite_imports(path.read_text(encoding="utf-8"), rel,
                                                        js=path.suffix == ".js")
                unknown.extend(e for e in errors if "has no Plasma 5 equivalent" not in e)
        self.assertEqual(unknown, [])

    def test_real_repo_check_passes(self):
        """US-106: the drift guard passes on the committed tree."""
        result = self.run_tool("check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("plasma5: check ok", result.stdout)


class UpgradePathTests(unittest.TestCase):
    """E2E-205 / US-104: what the Plasma 5 package writes, the Plasma 6 package reads as is.

    The backend state comes from the built Plasma 5 package's radar.py (as its widget runs it);
    the next poll by the Plasma 6 radar.py must continue that state (no baseline reset, item
    actions kept). The settings are KConfig entries of contents/config/main.xml, so both packages
    must declare the same keys and their settings pages the same cfg_ properties.
    """

    SETTINGS = json.dumps({"ghHost": "github.com", "includeDrafts": True, "notificationsInterval": 60})

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="plasma5-upgrade-")
        cls.package = Path(cls.tmp) / "plasma5"
        result = subprocess.run([sys.executable, str(TOOL), "build", "--out", str(cls.package)], cwd=str(ROOT),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=120)
        if result.returncode != 0:
            shutil.rmtree(cls.tmp, True)
            raise AssertionError(result.stderr)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def radar(self, code_dir, state_dir, *args, scenario="scenario_mixed", now=None):
        env = dict(os.environ, RADAR_GH=str(ROOT / "tests" / "fake_gh.py"), RADAR_STATE_DIR=state_dir,
                   RADAR_FAKE_SCENARIO=scenario, RADAR_DND="0", PYTHONDONTWRITEBYTECODE="1")
        env.pop("RADAR_NOW", None)
        if now:
            env["RADAR_NOW"] = now
        result = subprocess.run([sys.executable, str(Path(code_dir) / "radar.py")] + list(args), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_e2e205_plasma6_continues_plasma5_state(self):
        state = tempfile.mkdtemp(prefix="plasma5-state-")
        self.addCleanup(shutil.rmtree, state, True)
        p5, p6 = self.package / "contents" / "code", ROOT / "contents" / "code"
        common = ["--host", "github.com", "--instance", "7", "--settings", self.SETTINGS]
        first = self.radar(p5, state, "poll", *common, now="2026-12-23T18:00:00Z")
        self.assertTrue(first["events"]["baseline"])
        muted, snoozed = first["items"][0]["id"], first["items"][1]["id"]
        self.radar(p5, state, "act", "--host", "github.com", "--instance", "7", "mute", muted,
                   now="2026-12-23T18:01:00Z")
        self.radar(p5, state, "act", "--host", "github.com", "--instance", "7", "snooze", snoozed, "--for", "4h",
                   now="2026-12-23T18:01:00Z")
        after_p5 = self.radar(p5, state, "state", "--host", "github.com", "--instance", "7")

        # Upgrade: the Plasma 6 package polls the same instance (its first tick after the switch).
        nxt = self.radar(p6, state, "poll", *common, scenario="scenario_rerequest", now="2026-12-23T18:10:00Z")
        self.assertIsNone(nxt["error"])
        self.assertFalse(nxt["events"]["baseline"], "the Plasma 6 package reset the baseline")
        self.assertGreater(nxt["seq"], first["seq"])
        self.assertEqual([p["reason"]["code"] for p in nxt["events"]["popups"]], ["review_requested"])
        self.assertEqual((nxt["counts"]["muted"], nxt["counts"]["snoozed"]), (1, 1))
        after_p6 = self.radar(p6, state, "state", "--host", "github.com", "--instance", "7")
        for key in ("muted", "snooze"):
            self.assertEqual(after_p6["items"][muted if key == "muted" else snoozed][key],
                             after_p5["items"][muted if key == "muted" else snoozed][key])

    def test_e2e205_same_config_keys(self):
        import re
        import xml.etree.ElementTree as ET

        def keys(main_xml):
            ns = "{http://www.kde.org/standards/kcfg/1.0}"
            return [e.get("name") for e in ET.parse(str(main_xml)).getroot().iter(ns + "entry")]

        p6_keys = keys(ROOT / "contents" / "config" / "main.xml")
        self.assertTrue(p6_keys)
        self.assertEqual(keys(self.package / "contents" / "config" / "main.xml"), p6_keys)
        cfg = re.compile(r"\bcfg_(\w+?)(?:Default)?\b")
        for page in ("configGeneral.qml", "configScope.qml", "configFavorites.qml", "configNotifications.qml",
                     "configMuted.qml"):
            p6 = set(cfg.findall((ROOT / "contents" / "ui" / page).read_text(encoding="utf-8")))
            p5 = set(cfg.findall((self.package / "contents" / "ui" / page).read_text(encoding="utf-8")))
            self.assertEqual(p5, p6, page)
            self.assertLessEqual(p6, set(p6_keys), page)


if __name__ == "__main__":
    unittest.main()
