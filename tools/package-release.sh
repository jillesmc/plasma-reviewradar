#!/usr/bin/env bash
# Builds and checks both release packages from the repository root:
#   <id>-<version>-plasma6.plasmoid  metadata.json + contents/ + LICENSE
#   <id>-<version>-plasma5.plasmoid  build/plasma5 from `tools/plasma5.py build --zip`
#
# Usage: tools/package-release.sh VERSION [--out DIR]
#   VERSION  release version, with or without a leading "v"; must equal
#            KPlugin.Version in metadata.json (the Plasma 5 file name uses it)
#   --out    output directory (default build/release)
# Prints the two package paths on success. Needs python3 and unzip.
# The release-please workflow runs it and uploads both files; run it locally
# for a dry run.
set -euo pipefail

usage() { echo "usage: tools/package-release.sh VERSION [--out DIR]" >&2; exit 2; }
fail() {
    if [[ ${GITHUB_ACTIONS:-} == true ]]; then echo "::error::$*" >&2; else echo "package-release: $*" >&2; fi
    exit 1
}

version="" out=build/release
while (($#)); do
    case $1 in
        --out) (($# >= 2)) || usage; out=$2; shift 2 ;;
        -h|--help) usage ;;
        -*) usage ;;
        *) [[ -z $version ]] || usage; version=${1#v}; shift ;;
    esac
done
[[ -n $version ]] || usage

cd "$(dirname "$(readlink -f "$0")")/.."
mkdir -p "$out"

meta() { python3 -c 'import json,sys; print(json.load(open("metadata.json"))["KPlugin"][sys.argv[1]])' "$1"; }
id=$(meta Id) || fail "metadata.json is not valid JSON or lacks KPlugin.Id"
meta_version=$(meta Version) || fail "metadata.json lacks KPlugin.Version"
[[ $version == "$meta_version" ]] \
    || fail "version $version does not match KPlugin.Version $meta_version in metadata.json"

# Byte-compile the backend (python3 -m py_compile semantics) into a temporary
# directory, so no __pycache__ lands in the tree or in either package.
python3 - <<'EOF' || fail "backend does not compile (see the error above)"
import pathlib, py_compile, sys, tempfile
bad = 0
with tempfile.TemporaryDirectory() as tmp:
    for i, path in enumerate(sorted(pathlib.Path("contents").rglob("*.py"))):
        try:
            py_compile.compile(str(path), cfile=str(pathlib.Path(tmp, "%d.pyc" % i)), doraise=True)
        except py_compile.PyCompileError as exc:
            print(exc.msg, file=sys.stderr)
            bad = 1
sys.exit(bad)
EOF

p6=$out/$id-$version-plasma6.plasmoid
p5=$out/$id-$version-plasma5.plasmoid

# Plasma 6: the repository package as is, with the entries `zip -r metadata.json
# contents LICENSE -x '*/__pycache__/*' '*.pyc'` produced (directories included).
python3 - "$p6" <<'EOF'
import os, sys, zipfile
target = sys.argv[1]
tmp = os.path.join(os.path.dirname(target) or ".", "." + os.path.basename(target) + ".tmp")
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.write("metadata.json")
    for dirpath, dirnames, filenames in os.walk("contents"):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        archive.write(dirpath)
        for name in sorted(filenames):
            if not name.endswith(".pyc"):
                archive.write(os.path.join(dirpath, name))
    archive.write("LICENSE")
os.replace(tmp, target)
EOF

# Plasma 5: generated package (runs the drift guard first).
python3 tools/plasma5.py build --zip >&2 || fail "tools/plasma5.py build failed"
built=build/$id-$version-plasma5.plasmoid
[[ -f $built ]] || fail "tools/plasma5.py did not write $built"
[[ $(readlink -f "$built") == "$(readlink -f "$p5")" ]] || cp "$built" "$p5"

check_content() {
    local file=$1 listing need
    listing=$(unzip -Z1 "$file") || fail "$file is not a valid zip"
    for need in metadata.json LICENSE contents/ui/main.qml contents/code/radar.py \
                contents/code/radar/__init__.py contents/code/radar/query.graphql; do
        grep -qx "$need" <<<"$listing" || fail "$need missing from $file"
    done
    if grep -E '(^|/)(__pycache__/|tests/)|\.pyc$' <<<"$listing"; then
        fail "$file contains caches or tests"
    fi
}

# $1 file, $2 expected API ("6" or "5"); both keep the root Id and Version.
check_metadata() {
    unzip -p "$1" metadata.json | python3 -c '
import json, sys
api, id_, version = sys.argv[1:4]
m = json.load(sys.stdin)
p = m.get("KPlugin", {})
errors = []
if (p.get("Id"), p.get("Version")) != (id_, version):
    errors.append("KPlugin Id/Version %r/%r, expected %r/%r" % (p.get("Id"), p.get("Version"), id_, version))
if api == "6" and m.get("X-Plasma-API-Minimum-Version") != "6.0":
    errors.append("X-Plasma-API-Minimum-Version must be 6.0")
if api == "5":
    if "X-Plasma-API-Minimum-Version" in m:
        errors.append("must not contain X-Plasma-API-Minimum-Version")
    if m.get("X-Plasma-API") != "declarativeappletscript":
        errors.append("X-Plasma-API must be declarativeappletscript")
    if m.get("X-Plasma-MainScript") != "ui/main.qml":
        errors.append("X-Plasma-MainScript must be ui/main.qml")
for e in errors:
    print(e, file=sys.stderr)
sys.exit(1 if errors else 0)
' "$2" "$id" "$version" || fail "$1: metadata.json check failed"
}

check_content "$p6"
check_metadata "$p6" 6
check_content "$p5"
check_metadata "$p5" 5

echo "$p6"
echo "$p5"
