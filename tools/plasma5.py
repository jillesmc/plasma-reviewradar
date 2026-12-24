#!/usr/bin/env python3
"""Build the Plasma 5.27 package of Review Radar from the Plasma 6 source tree.

The Plasma 6 widget in contents/ is the source of truth. Files that need a different
implementation on Plasma 5 have a variant in plasma5/contents/..., listed in
plasma5/overlay.json with the SHA-256 of the Plasma 6 file the variant was last
reconciled with. Every other file is copied and only gets its QML imports versioned
(import table) and a few literal Kirigami 6 symbols replaced (symbol table).

Commands (run from anywhere; paths are resolved against the repository root):

  build [--out DIR] [--zip]   check, then build the package in DIR (default build/plasma5);
                              --zip also writes build/<id>-<version>-plasma5.plasmoid
  check                       drift guard: every variant's base hash must match its Plasma 6 file
  rebase PATH... | --all      record the current hash of those Plasma 6 files in plasma5/overlay.json
  rewrite-tests [--out DIR]   copy tests/qml with Plasma 5 imports to DIR (default build/plasma5-tests),
                              pointing ../../contents/ui/*.js imports at build/plasma5/contents/ui/

Exit codes: 0 success, 1 check or build failure, 2 usage error.
Stdlib only. This script never edits contents/ or plasma5/ (rebase writes plasma5/overlay.json).
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent

# Plasma 6 (unversioned) module -> Plasma 5.27 / KF 5.103 / Qt 5.15 import.
# None: the module has no Plasma 5 equivalent; a file importing it needs a variant.
IMPORT_TABLE = {
    "QtQuick": "QtQuick 2.15",
    "QtQuick.Layouts": "QtQuick.Layouts 1.15",
    "QtQuick.Controls": "QtQuick.Controls 2.15",
    "QtQuick.Window": "QtQuick.Window 2.15",
    "QtQuick.Shapes": "QtQuick.Shapes 1.15",
    "QtQuick.Dialogs": "QtQuick.Dialogs 1.3",
    "QtTest": "QtTest 1.15",
    "org.kde.kirigami": "org.kde.kirigami 2.20",
    "org.kde.plasma.plasmoid": "org.kde.plasma.plasmoid 2.0",
    "org.kde.plasma.core": "org.kde.plasma.core 2.0",
    "org.kde.plasma.components": "org.kde.plasma.components 3.0",
    "org.kde.plasma.extras": "org.kde.plasma.extras 2.0",
    "org.kde.plasma.workspace.components": "org.kde.plasma.workspace.components 2.0",
    "org.kde.plasma.configuration": "org.kde.plasma.configuration 2.0",
    "org.kde.kquickcontrolsaddons": "org.kde.kquickcontrolsaddons 2.0",
    "org.kde.kcmutils": "org.kde.kcm 1.6",
    "org.kde.notification": "org.kde.notification 1.0",
    "org.kde.plasma.plasma5support": None,
    "org.kde.ksvg": None,
}

# Literal replacements for Kirigami 6 symbols that KF 5.103 lacks. Applied to
# non-variant files only. Keep it short: a change of behavior needs a variant instead.
SYMBOL_TABLE = [
    ("Kirigami.Units.cornerRadius", "Kirigami.Units.smallSpacing"),
]

TEXT_SUFFIXES = (".qml", ".js")
SKIP_DIRS = {"__pycache__"}
SKIP_SUFFIXES = (".pyc",)
PACKAGE_ENTRIES = {"metadata.json", "contents", "LICENSE"}
MANIFEST = PurePosixPath("plasma5/overlay.json")
VARIANT_ROOT = PurePosixPath("plasma5")
TOOL = "python3 tools/plasma5.py"

QML_IMPORT = re.compile(r"^(?P<lead>\s*)import\s+(?P<rest>.*?)(?P<tail>\s*;?\s*(?://.*)?)$")
JS_IMPORT = re.compile(r"^(?P<lead>\s*)\.import\s+(?P<rest>.*?)(?P<tail>\s*;?\s*(?://.*)?)$")
MODULE_SPEC = re.compile(
    r"^(?P<module>[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*)"
    r"(?:\s+(?P<version>\d+(?:\.\d+)?))?"
    r"(?:\s+as\s+(?P<alias>[A-Za-z_]\w*))?$"
)
QUOTED_SPEC = re.compile(r'^"(?P<path>[^"]*)"(?P<suffix>(?:\s+as\s+[A-Za-z_]\w*)?)$')
SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


class Failure(Exception):
    """A check or build failure: every message is printed, then exit 1."""

    def __init__(self, messages):
        super().__init__("\n".join(messages))
        self.messages = list(messages)


class UsageError(Exception):
    """Bad command line or arguments: exit 2."""


def say(message, stream=None):
    print("plasma5: " + message, file=stream or sys.stdout)


def warn(message):
    say("warning: " + message, sys.stderr)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def short(digest):
    return (digest or "?")[:12] + "\u2026"


def read_text(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


# --- import rewriting -------------------------------------------------------


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def version_too_new(module, version):
    """True when an explicit import version cannot exist on Qt 5 / KF5.

    Major 6 or more is Qt 6 / KF6. For a module the table maps to itself, a version
    above the table's is also refused (the table holds the Qt 5.15 / KF 5.103 version).
    """
    if version_key(version)[0] >= 6:
        return True
    target = IMPORT_TABLE.get(module)
    if target is None:
        return False
    target_module, _, target_version = target.partition(" ")
    return target_module == module and version_key(version) > version_key(target_version)


def rewrite_import_line(line, js=False):
    """Rewrite one source line. Returns (new_line, problem); problem is None or (kind, module).

    kind is "unknown" (module not in the table), "forbidden" (no Plasma 5 equivalent),
    "version" (an explicit version Qt 5 does not have: major 6 or more, or above the
    table's version of that module; module is then "<module> <version>") or "unparsed"
    (an import line this script cannot read). Non-import lines, relative imports and
    imports that already carry a Qt 5 version come back unchanged.
    """
    body = line.rstrip("\r\n")
    newline = line[len(body):]
    match = (JS_IMPORT if js else QML_IMPORT).match(body)
    if not match:
        return line, None
    rest = match.group("rest")
    if QUOTED_SPEC.match(rest):
        return line, None
    spec = MODULE_SPEC.match(rest)
    if not spec:
        return line, ("unparsed", rest)
    module = spec.group("module")
    if module in IMPORT_TABLE and IMPORT_TABLE[module] is None:
        return line, ("forbidden", module)
    if spec.group("version"):
        version = spec.group("version")
        if version_too_new(module, version):
            return line, ("version", "%s %s" % (module, version))
        return line, None
    if module not in IMPORT_TABLE:
        return line, ("unknown", module)
    target = IMPORT_TABLE[module]
    if spec.group("alias"):
        target += " as " + spec.group("alias")
    keyword = ".import" if js else "import"
    return "%s%s %s%s%s" % (match.group("lead"), keyword, target, match.group("tail"), newline), None


def rewrite_imports(text, rel, js=False):
    """Rewrite every import line of a .qml/.js source. Returns (text, error messages)."""
    out = []
    errors = []
    for number, line in enumerate(text.splitlines(keepends=True), start=1):
        new_line, problem = rewrite_import_line(line, js=js)
        out.append(new_line)
        if problem is None:
            continue
        kind, module = problem
        where = "%s:%d" % (rel, number)
        if kind == "unknown":
            errors.append("unknown import '%s' at %s (add it to the import table or give the file a variant)"
                          % (module, where))
        elif kind == "version":
            errors.append("import '%s' at %s has no Plasma 5 version (drop the version to use the "
                          "import table, or give the file a variant in plasma5/)" % (module, where))
        elif kind == "forbidden":
            errors.append("import '%s' at %s has no Plasma 5 equivalent (give the file a variant in plasma5/)"
                          % (module, where))
        else:
            errors.append("cannot parse import '%s' at %s" % (module, where))
    return "".join(out), errors


# --- manifest and drift guard ----------------------------------------------


def normalize_rel(root, value):
    """Turn a user path (relative to cwd or root, or absolute) into a POSIX path relative to root."""
    path = Path(value)
    candidates = [path] if path.is_absolute() else [Path.cwd() / path, root / path]
    for candidate in candidates:
        try:
            rel = PurePosixPath(Path(os.path.normpath(str(candidate))).relative_to(root).as_posix())
        except ValueError:
            continue
        if rel.parts and rel.parts[0] == "contents":
            return rel
    raise UsageError("%s is not a file under contents/" % value)


def load_manifest(root):
    path = root / MANIFEST
    if not path.is_file():
        raise Failure(["missing %s" % MANIFEST])
    try:
        data = json.loads(read_text(path))
    except ValueError as exc:
        raise Failure(["%s is not valid JSON: %s" % (MANIFEST, exc)])
    if not isinstance(data, dict):
        raise Failure(["%s must be a JSON object" % MANIFEST])
    errors = []
    for rel, entry in data.items():
        pure = PurePosixPath(rel)
        if pure.is_absolute() or ".." in pure.parts or not pure.parts or pure.parts[0] != "contents" \
                or str(pure) != rel:
            errors.append("manifest entry '%s' must be a normalized path under contents/" % rel)
        elif not isinstance(entry, dict) or not isinstance(entry.get("base_sha256"), str) \
                or not SHA256_HEX.match(entry["base_sha256"]):
            errors.append("manifest entry %s needs a \"base_sha256\" (64 lowercase hex digits)" % rel)
    if errors:
        raise Failure(errors)
    return data


def variant_files(root):
    """Every file under plasma5/contents/, as base paths (contents/...)."""
    base = root / VARIANT_ROOT / "contents"
    found = []
    if base.is_dir():
        for dirpath, dirnames, filenames in os.walk(str(base)):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for name in sorted(filenames):
                if name.endswith(SKIP_SUFFIXES):
                    continue
                rel = Path(dirpath, name).relative_to(root / VARIANT_ROOT).as_posix()
                found.append(rel)
    return found


def drift_messages(root, manifest):
    """Problems found by the drift guard, one message (with hint lines) per problem."""
    messages = []
    for rel in sorted(manifest):
        base = root / rel
        variant = root / VARIANT_ROOT / rel
        if not variant.is_file():
            messages.append("manifest entry %s has no variant file %s/%s" % (rel, VARIANT_ROOT, rel))
        if not base.is_file():
            messages.append("manifest entry %s: the Plasma 6 file is missing (remove the entry and %s/%s)"
                            % (rel, VARIANT_ROOT, rel))
            continue
        recorded = manifest[rel]["base_sha256"]
        current = sha256_file(base)
        if recorded != current:
            messages.append(
                "stale variant %s (recorded %s, current %s)\n"
                "  review: git log -p -- %s   update: %s/%s   then: %s rebase %s"
                % (rel, short(recorded), short(current), rel, VARIANT_ROOT, rel, TOOL, rel))
    for rel in variant_files(root):
        if rel not in manifest:
            messages.append("variant %s/%s has no entry in %s (after reconciling it, run: %s rebase %s)"
                            % (VARIANT_ROOT, rel, MANIFEST, TOOL, rel))
    return messages


def run_check(root):
    manifest = load_manifest(root)
    messages = drift_messages(root, manifest)
    if messages:
        raise Failure(messages)
    return manifest


def write_manifest(root, manifest):
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    target = root / MANIFEST
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".overlay.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    os.replace(tmp, str(target))


def run_rebase(root, paths, everything):
    manifest = load_manifest(root)
    if everything:
        warn("rebase --all records every current hash without review; "
             "use it only after reconciling every variant")
        targets = sorted(manifest)
    else:
        targets = [str(normalize_rel(root, value)) for value in paths]
    errors = []
    for rel in targets:
        if not (root / rel).is_file():
            errors.append("cannot rebase %s: the Plasma 6 file does not exist" % rel)
        elif not (root / VARIANT_ROOT / rel).is_file():
            errors.append("cannot rebase %s: no variant file %s/%s" % (rel, VARIANT_ROOT, rel))
    if errors:
        raise Failure(errors)
    for rel in targets:
        current = sha256_file(root / rel)
        previous = manifest.get(rel, {}).get("base_sha256")
        manifest[rel] = {"base_sha256": current}
        if previous is None:
            say("rebase %s: added (%s)" % (rel, short(current)))
        elif previous == current:
            say("rebase %s: unchanged (%s)" % (rel, short(current)))
        else:
            say("rebase %s: %s -> %s" % (rel, short(previous), short(current)))
    write_manifest(root, manifest)


# --- build -------------------------------------------------------------------


def generate_metadata(source):
    """Plasma 5 metadata from the Plasma 6 metadata.json (a dict, key order kept)."""
    out = {}
    for key, value in source.items():
        if key == "X-Plasma-API-Minimum-Version":
            continue
        out[key] = value
    out["X-Plasma-API"] = "declarativeappletscript"
    out["X-Plasma-MainScript"] = "ui/main.qml"
    plugin = dict(out.get("KPlugin") or {})
    # KF5's KPluginMetaData reads ServiceTypes from the KPlugin object.
    plugin["ServiceTypes"] = ["Plasma/Applet"]
    out["KPlugin"] = plugin
    return out


def resolve_out(root, value, default):
    out = Path(os.path.abspath(value)) if value else root / default
    protected = [root / "contents", root / VARIANT_ROOT, root / "tests", root / "tools", root / ".git"]
    if out == root or out in root.parents:
        raise UsageError("refusing to use %s as output: it contains the repository" % out)
    for path in protected:
        if out == path or path in out.parents:
            raise UsageError("refusing to use %s as output: it is inside %s" % (out, path.relative_to(root)))
    return out


def clear_out(out, allowed):
    """Empty the output directory; refuse if it holds anything a build did not write."""
    if not out.exists():
        return
    if not out.is_dir():
        raise UsageError("output %s exists and is not a directory" % out)
    stray = sorted(entry.name for entry in out.iterdir() if entry.name not in allowed)
    if stray:
        raise UsageError("refusing to clean %s: it holds files a build did not write (%s)"
                         % (out, ", ".join(stray[:5])))
    shutil.rmtree(str(out))


def copy_tree(src, dst):
    def ignore(_directory, names):
        return [n for n in names if n in SKIP_DIRS or n.endswith(SKIP_SUFFIXES)]

    shutil.copytree(str(src), str(dst), ignore=ignore)


def build_package(root, out):
    """Assemble the Plasma 5 package in out. Raises Failure with every problem found."""
    manifest = run_check(root)
    metadata_path = root / "metadata.json"
    try:
        metadata = json.loads(read_text(metadata_path))
    except (OSError, ValueError) as exc:
        raise Failure(["cannot read metadata.json: %s" % exc])
    for required in ("contents", "LICENSE"):
        if not (root / required).exists():
            raise Failure(["missing %s in %s" % (required, root)])

    clear_out(out, PACKAGE_ENTRIES)
    out.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=str(out.parent), prefix="." + out.name + "."))
    try:
        copy_tree(root / "contents", staging / "contents")
        shutil.copy2(str(root / "LICENSE"), str(staging / "LICENSE"))
        for rel in sorted(manifest):
            shutil.copyfile(str(root / VARIANT_ROOT / rel), str(staging / rel))

        errors = []
        used = set()
        variants = set(manifest)
        for dirpath, dirnames, filenames in os.walk(str(staging / "contents")):
            dirnames.sort()
            for name in sorted(filenames):
                if not name.endswith(TEXT_SUFFIXES):
                    continue
                path = Path(dirpath, name)
                rel = path.relative_to(staging).as_posix()
                text = read_text(path)
                new_text, problems = rewrite_imports(text, rel, js=name.endswith(".js"))
                errors.extend(problems)
                if rel not in variants:
                    for old, new in SYMBOL_TABLE:
                        if old in new_text:
                            used.add(old)
                            new_text = new_text.replace(old, new)
                if new_text != text:
                    write_text(path, new_text)
        if errors:
            raise Failure(errors)
        for old, _new in SYMBOL_TABLE:
            if old not in used:
                warn("symbol table entry '%s' matched nothing in non-variant files (remove it from the table)"
                     % old)
        write_text(staging / "metadata.json",
                   json.dumps(generate_metadata(metadata), indent=4, ensure_ascii=False) + "\n")
        if out.exists():
            shutil.rmtree(str(out))
        os.replace(str(staging), str(out))
    except BaseException:
        shutil.rmtree(str(staging), ignore_errors=True)
        raise
    return metadata


def package_name(metadata):
    plugin = metadata.get("KPlugin") or {}
    return "%s-%s-plasma5.plasmoid" % (plugin.get("Id", "plasmoid"), plugin.get("Version", "0"))


def write_zip(package_dir, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    files = []
    for dirpath, dirnames, filenames in os.walk(str(package_dir)):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if not name.endswith(SKIP_SUFFIXES):
                files.append(Path(dirpath, name))
    tmp = target.with_name("." + target.name + ".tmp")
    with zipfile.ZipFile(str(tmp), "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files, key=lambda p: p.relative_to(package_dir).as_posix()):
            archive.write(str(path), path.relative_to(package_dir).as_posix())
    os.replace(str(tmp), str(target))


# --- rewrite-tests -----------------------------------------------------------


def rewrite_test_paths(text, src_dir, out_dir, root, package):
    """Point relative imports that resolve into root/contents at the same file in package."""
    contents = root / "contents"

    def fix(line):
        body = line.rstrip("\r\n")
        match = QML_IMPORT.match(body) or JS_IMPORT.match(body)
        if not match:
            return line
        quoted = QUOTED_SPEC.match(match.group("rest"))
        if not quoted:
            return line
        target = Path(os.path.normpath(str(src_dir / quoted.group("path"))))
        if target != contents and contents not in target.parents:
            return line
        moved = package / target.relative_to(root)
        new_path = Path(os.path.relpath(str(moved), str(out_dir))).as_posix()
        start, end = match.span("rest")
        return body[:start] + '"%s"%s' % (new_path, quoted.group("suffix")) + body[end:] + line[len(body):]

    return "".join(fix(line) for line in text.splitlines(keepends=True))


def run_rewrite_tests(root, out):
    source = root / "tests" / "qml"
    package = root / "build" / "plasma5"
    if not source.is_dir():
        raise Failure(["missing tests/qml"])
    clear_out(out, {p.name for p in source.iterdir()})
    errors = []
    written = []
    for dirpath, dirnames, filenames in os.walk(str(source)):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.endswith(SKIP_SUFFIXES):
                continue
            src = Path(dirpath, name)
            rel = src.relative_to(source)
            dst = out / rel
            if name.endswith(TEXT_SUFFIXES):
                text = read_text(src)
                text, problems = rewrite_imports(text, src.relative_to(root).as_posix(), js=name.endswith(".js"))
                errors.extend(problems)
                text = rewrite_test_paths(text, src.parent, dst.parent, root, package)
                written.append((dst, text, None))
            else:
                written.append((dst, None, src))
    if errors:
        raise Failure(errors)
    for dst, text, src in written:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            shutil.copy2(str(src), str(dst))
        else:
            write_text(dst, text)
    if not package.is_dir():
        warn("%s does not exist yet; run '%s build' before running the rewritten tests"
             % (package.relative_to(root), TOOL))
    return len(written)


# --- command line ------------------------------------------------------------


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        say("usage error: " + message, sys.stderr)
        sys.exit(2)


def parse_args(argv):
    parser = Parser(prog="plasma5.py", description="Build and check the Plasma 5 package of Review Radar.")
    sub = parser.add_subparsers(dest="command", parser_class=Parser)
    build = sub.add_parser("build", help="check, then build the Plasma 5 package")
    build.add_argument("--out", help="package directory (default build/plasma5)")
    build.add_argument("--zip", action="store_true",
                       help="also write build/<id>-<version>-plasma5.plasmoid")
    sub.add_parser("check", help="fail if a Plasma 5 variant is stale")
    rebase = sub.add_parser("rebase", help="record current base hashes after reconciling variants")
    rebase.add_argument("paths", nargs="*", metavar="PATH")
    rebase.add_argument("--all", action="store_true", help="every manifest entry (skips review)")
    tests = sub.add_parser("rewrite-tests", help="copy tests/qml with Plasma 5 imports")
    tests.add_argument("--out", help="output directory (default build/plasma5-tests)")
    args = parser.parse_args(argv)
    if not args.command:
        parser.error("a command is required (build, check, rebase, rewrite-tests)")
    if args.command == "rebase" and bool(args.paths) == bool(args.all):
        parser.error("rebase needs PATH... or --all (not both)")
    return args


def main(argv=None, root=ROOT):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "check":
            manifest = run_check(root)
            say("check ok (%d variant%s)" % (len(manifest), "" if len(manifest) == 1 else "s"))
        elif args.command == "rebase":
            run_rebase(root, args.paths, args.all)
        elif args.command == "build":
            out = resolve_out(root, args.out, "build/plasma5")
            metadata = build_package(root, out)
            say("built %s" % out)
            if args.zip:
                target = root / "build" / package_name(metadata)
                write_zip(out, target)
                say("wrote %s" % target)
        elif args.command == "rewrite-tests":
            out = resolve_out(root, args.out, "build/plasma5-tests")
            count = run_rewrite_tests(root, out)
            say("wrote %d file%s to %s" % (count, "" if count == 1 else "s", out))
    except UsageError as exc:
        say("usage error: %s" % exc, sys.stderr)
        return 2
    except Failure as exc:
        for message in exc.messages:
            say(message, sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
