#!/usr/bin/env bash
# IT-205: per-page config smoke test of a built Plasma 5 package (run-checks.sh `config`).
#   docker/plasma5/config-smoke.sh build/plasma5
#
# Plasma 5.27's plasmoidviewer cannot open the applet settings dialog, so each
# page listed in contents/config/config.qml is loaded by Qt5 qmltestrunner
# (config-smoke/tst_config.qml) with stubbed org.kde.plasma.plasmoid and
# org.kde.plasma.configuration modules (config-smoke/imports/). The pages run
# the package's real backend (radar.py state, list-sounds, check-sound, act
# unmute) against a temporary RADAR_STATE_DIR seeded with tests/fake_gh.py, and
# tests/fake_pw_metadata.sh stands in for pw-metadata (IT-305: the system mute).
# Fails on a test failure or on any QML error or warning from the package.
set -euo pipefail

[[ $# == 1 && -f $1/metadata.json ]] || { echo "usage: config-smoke.sh PACKAGE_DIR" >&2; exit 2; }
HERE=$(dirname "$(readlink -f "$0")")
ROOT=$(readlink -f "$HERE/../..")
PKG=$(readlink -f "$1")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/home" "$tmp/state" "$tmp/runtime"
chmod 700 "$tmp/runtime"
cp -R "$HERE/config-smoke/." "$tmp/"
mkdir "$tmp/bin"
cp "$ROOT/tests/fake_pw_metadata.sh" "$tmp/bin/pw-metadata"
echo unknown >"$tmp/mute"

export HOME=$tmp/home XDG_RUNTIME_DIR=$tmp/runtime XDG_CONFIG_HOME=$tmp/home/.config \
    XDG_DATA_HOME=$tmp/home/.local/share XDG_CACHE_HOME=$tmp/home/.cache \
    RADAR_STATE_DIR=$tmp/state RADAR_GH=$ROOT/tests/fake_gh.py RADAR_FAKE_SCENARIO=scenario_mixed \
    PATH=$tmp/bin:$PATH FAKE_PW_STATE=$tmp/mute \
    RADAR_DND=0 PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
    QT_QUICK_CONTROLS_STYLE=org.kde.desktop \
    QML2_IMPORT_PATH=$tmp/imports${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}

# Seed instance 1 (the stub Plasmoid.id): one poll, then mute the first item.
radar=$PKG/contents/code/radar.py
python3 "$radar" poll --host github.com --instance 1 --force >"$tmp/poll.json" 2>/dev/null
muted=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["items"][0]["id"])' "$tmp/poll.json")
python3 "$radar" act --host github.com --instance 1 mute "$muted" >/dev/null 2>&1

# Is Qt.labs.platform installed (qml-module-qt-labs-platform, only a Recommends on
# Debian 12)? Without it the Notifications page falls back to QtQuick.Dialogs 1.3.
labs=false
IFS=: read -ra qml_dirs <<<"${QML2_IMPORT_PATH:-}"
for dir in "${qml_dirs[@]}" /usr/lib/*/qt5/qml /usr/lib/qt5/qml; do
    [[ -f $dir/Qt/labs/platform/qmldir ]] && labs=true
done

# package.js: package URL, main.xml defaults (typed), the muted item id and $labs.
python3 - "$PKG" "$muted" "$labs" >"$tmp/package.js" <<'EOF'
import json, sys, xml.etree.ElementTree as ET
pkg, muted, labs = sys.argv[1], sys.argv[2], sys.argv[3] == "true"
ns = {"k": "http://www.kde.org/standards/kcfg/1.0"}
defaults = {}
for entry in ET.parse(pkg + "/contents/config/main.xml").getroot().iterfind(".//k:entry", ns):
    kind = entry.get("type")
    node = entry.find("k:default", ns)
    text = node.text or "" if node is not None else ""
    if kind == "Bool":
        value = text.strip() == "true"
    elif kind == "Int":
        value = int(text or 0)
    elif kind == "StringList":
        value = [part for part in text.split(",") if part]
    else:
        value = text
    defaults[entry.get("name")] = value
print(".pragma library")
print("var PACKAGE = %s;" % json.dumps("file://" + pkg))
print("var DEFAULTS = %s;" % json.dumps(defaults))
print("var MUTED_ID = %s;" % json.dumps(muted))
print("var LABS_PLATFORM = %s;" % json.dumps(labs))
EOF

rc=0
qmltestrunner -input "$tmp/tst_config.qml" >"$tmp/out.log" 2>&1 || rc=$?
cat "$tmp/out.log"
# Qt Quick Layouts' "Detected recursive rearrange" names no file; only the pages log it here.
hits=$(grep -E "file://[^ ]*${PKG//./\\.}|Detected recursive rearrange" "$tmp/out.log" || true)
if [[ -n $hits ]]; then
    echo "config-smoke: FAIL: QML errors/warnings from the package:" >&2
    printf '%s\n' "$hits" >&2
    exit 1
fi
((rc == 0)) || { echo "config-smoke: FAIL: qmltestrunner exit $rc" >&2; exit 1; }
echo "config-smoke: OK (General, Scope, Favorites, Notifications, Muted load, save and apply)"
