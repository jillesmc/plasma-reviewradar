#!/usr/bin/env bash
# Plasma 5.27 checks, run inside the docker/plasma5 image with the repo at /src:
#   docker build -t reviewradar-plasma5 docker/plasma5
#   docker run --rm -v "$PWD":/src -w /src reviewradar-plasma5 docker/plasma5/run-checks.sh
#
# Steps, in order (IT-201..IT-205 of the plasma5-support spec):
#   unit     python3 -m unittest discover -s tests              (IT-201, Python 3.11)
#   build    python3 tools/plasma5.py build                      (-> build/plasma5)
#   qmltest  tools/plasma5.py rewrite-tests + Qt5 qmltestrunner  (IT-202;
#            a binding loop in the package fails: the tests open the menus)
#   qmllint  Qt5 qmllint over build/plasma5/contents/ui/*.qml    (IT-203; errors fail)
#   load     plasmoidviewer under Xvfb with tests/fake_gh.py     (IT-204; desktop and panel
#            form factor, a list grouped by three levels, plus two popup
#            states whose size bindings depend on wrapping text: the "hidden by
#            filters" banner and the no-data error placeholder; a log +
#            screenshot each)
#   config   docker/plasma5/config-smoke.sh: per-page settings test (IT-205)
#
# `run-checks.sh STEP...` runs only those steps. Environment:
#   RC_PACKAGE   package dir for load/config (default build/plasma5)
#   RC_SCENARIO  RADAR_FAKE_SCENARIO for all passes but error (default scenario_mixed)
#   RC_SECONDS   load test duration in seconds, per pass (default 20)
# Output: build/plasma5-check/ (run-checks.log, plasmoidviewer{,-panel,-grouped,-banner,-error}.{log,png}).
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")/../.."
ROOT=$PWD
OUT=$ROOT/build/plasma5-check
PACKAGE=${RC_PACKAGE:-build/plasma5}
SCENARIO=${RC_SCENARIO:-scenario_mixed}
SECONDS_TO_RUN=${RC_SECONDS:-20}
ALL_STEPS=(unit build qmltest qmllint load config)

# ---------------------------------------------------------------------------
# Internal: runs inside xvfb-run + dbus-run-session (see step_load), so
# D-Bus-activated services (kactivitymanagerd) see the Xvfb display.
if [[ ${1:-} == __viewer ]]; then
    log=$2 shot=$3
    shift 3
    plasmoidviewer "$@" >"$log" 2>&1 &
    pid=$!
    # Wait up to SECONDS_TO_RUN, returning early if the viewer dies.
    timeout "$SECONDS_TO_RUN" tail --pid="$pid" -f /dev/null || true
    alive=0
    kill -0 "$pid" 2>/dev/null && alive=1
    import -window root "$shot" || echo "run-checks: screenshot failed" >>"$log"
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    [[ $alive == 1 ]] || { echo "run-checks: plasmoidviewer exited before ${SECONDS_TO_RUN}s" >>"$log"; exit 1; }
    exit 0
fi

mkdir -p "$OUT"
LOG=$OUT/run-checks.log
: >"$LOG"
exec > >(tee -a "$LOG") 2>&1

current=""
on_exit() {
    local rc=$?
    if ((rc != 0)) && [[ -n $current ]]; then
        printf 'run-checks: FAIL: step %s (exit %s); log: %s\n' "$current" "$rc" "${LOG#"$ROOT"/}" >&2
    fi
    # Files created as root in a bind-mounted repo get handed back to its owner.
    if [[ $(id -u) == 0 ]] && [[ $(stat -c %u "$ROOT") != 0 ]]; then
        chown -R --reference="$ROOT" "$ROOT/build" 2>/dev/null || true
    fi
}
trap on_exit EXIT

say() { printf '\n=== run-checks: %s\n' "$*"; }
fail() { printf 'run-checks: FAIL: %s\n' "$*" >&2; exit 1; }

need_plasma5_tool() {
    [[ -f tools/plasma5.py ]] || fail "tools/plasma5.py not found: step '$1' needs the Plasma 5 build script (slice S1)"
}

step_unit() {
    say "unit: python3 -m unittest discover -s tests ($(python3 --version))"
    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
}

step_build() {
    need_plasma5_tool build
    say "build: python3 tools/plasma5.py build"
    python3 tools/plasma5.py build
}

step_qmltest() {
    need_plasma5_tool qmltest
    say "qmltest: rewrite-tests + qmltestrunner (Qt $(qmake -query QT_VERSION 2>/dev/null || echo 5))"
    python3 tools/plasma5.py rewrite-tests
    # Software Qt Quick: tst_menus and tst_fullview open a window, and offscreen
    # Qt 5 has no GL. PlasmaExtras.Representation (FullView) imports the Plasmoid
    # module, which exists only inside a Plasma shell: use the config smoke stub.
    # The style is the one plasmashell uses; its menu items can loop, others do not.
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QT_QUICK_CONTROLS_STYLE=org.kde.desktop \
        QML2_IMPORT_PATH=$ROOT/docker/plasma5/config-smoke/imports${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH} \
        qmltestrunner -input build/plasma5-tests 2>&1 | tee "$OUT/qmltest.log"
    ! grep -q "build/plasma5/contents/.*Binding loop detected" "$OUT/qmltest.log" \
        || fail "qmltest: binding loop in the package"
}

step_qmllint() {
    need_plasma5_tool qmllint
    say "qmllint: build/plasma5/contents/ui/*.qml"
    local f rc=0 out
    shopt -s nullglob
    local files=(build/plasma5/contents/ui/*.qml)
    shopt -u nullglob
    ((${#files[@]})) || fail "no QML files under build/plasma5/contents/ui (run the build step)"
    for f in "${files[@]}"; do
        # Qt 5.15 qmllint exits non-zero on errors; anything it prints is logged.
        if out=$(qmllint "$f" 2>&1); then
            [[ -z $out ]] || printf 'qmllint warning: %s\n%s\n' "$f" "$out"
        else
            printf 'qmllint error: %s\n%s\n' "$f" "$out"
            rc=1
        fi
    done
    ((rc == 0)) || fail "qmllint reported errors"
}

# Copy of package $1 at $2 with the main.xml defaults KEY=VALUE... changed. A
# load pass sets applet settings this way: Plasma 5.27's plasmoidviewer drops
# a pre-seeded plasmoidviewer-appletsrc Configuration group on start.
config_variant() {
    local src=$1 dst=$2
    shift 2
    cp -R "$src" "$dst"
    python3 - "$dst/contents/config/main.xml" "$@" <<'PY'
import re, sys
path, pairs = sys.argv[1], sys.argv[2:]
text = open(path, encoding="utf-8").read()
for pair in pairs:
    key, value = pair.split("=", 1)
    entry = r'(<entry name="%s"[^>]*>.*?<default>)[^<]*(</default>)' % re.escape(key)
    text, n = re.subn(entry, lambda m: m.group(1) + value + m.group(2), text, flags=re.S)
    if n != 1:
        sys.exit("run-checks: no <default> for config entry %r in %s" % (key, path))
open(path, "w", encoding="utf-8").write(text)
PY
}

# One bounded plasmoidviewer run: $1 pass name, $2 package dir, $3 fake_gh
# scenario, rest viewer options. Fresh HOME/state per run; fails on any QML
# message from the widget. The applet config it wrote is kept as $base.appletsrc.
load_pass() {
    local name=$1 pkg=$2 scenario=$3 id
    shift 3
    local base=plasmoidviewer
    [[ $name == desktop ]] || base=plasmoidviewer-$name
    local viewer_log=$OUT/$base.log shot=$OUT/$base.png tmp rc=0
    echo "load ($name): plasmoidviewer -a ${pkg#"$ROOT"/} $* (scenario $scenario)"
    tmp=$(mktemp -d)
    mkdir -p "$tmp/home" "$tmp/state" "$tmp/runtime"
    chmod 700 "$tmp/runtime"
    rm -f "$viewer_log" "$shot" "$OUT/$base.appletsrc"
    env HOME="$tmp/home" XDG_RUNTIME_DIR="$tmp/runtime" \
        XDG_CONFIG_HOME="$tmp/home/.config" XDG_DATA_HOME="$tmp/home/.local/share" \
        XDG_CACHE_HOME="$tmp/home/.cache" \
        QT_QPA_PLATFORM=xcb \
        RADAR_GH="$ROOT/tests/fake_gh.py" RADAR_FAKE_SCENARIO="$scenario" \
        RADAR_STATE_DIR="$tmp/state" RADAR_DND=0 RC_SECONDS="$SECONDS_TO_RUN" \
        xvfb-run -a -s "-screen 0 1280x900x24" \
        dbus-run-session -- \
        "$ROOT/docker/plasma5/run-checks.sh" __viewer "$viewer_log" "$shot" -a "$pkg" "$@" || rc=$?
    cp "$tmp/home/.config/plasmoidviewer-appletsrc" "$OUT/$base.appletsrc" 2>/dev/null || true
    rm -rf "$tmp"

    echo "--- $base.log"
    cat "$viewer_log"
    echo "--- end $base.log"
    [[ -s $shot ]] && echo "screenshot: ${shot#"$ROOT"/}" || echo "run-checks: no screenshot"
    ((rc == 0)) || fail "load test ($name): plasmoidviewer did not stay up (see ${viewer_log#"$ROOT"/})"

    # Any QML message from the widget fails: `qml:` console lines, file:
    # diagnostics (errors and warnings) that point into the package, and Qt Quick
    # Layouts' "Detected recursive rearrange" (it names no file; plasmoidviewer
    # with an empty applet logs none, so in this run it comes from the widget).
    local hits
    id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["KPlugin"]["Id"])' "$pkg/metadata.json")
    # plasmoidviewer's own shell logs these two `qml:` lines on every start.
    hits=$(grep -E "(^|[[:space:]])qml: |file://[^ ]*(${pkg//./\\.}|${id//./\\.})|Detected recursive rearrange" \
        "$viewer_log" \
        | grep -Ev '^qml: (View QML loaded|New Containment: ContainmentInterface\(0x[0-9a-f]+\))$' || true)
    if [[ -n $hits ]]; then
        printf '%s\n' "$hits"
        fail "load test ($name): QML errors/warnings from $id"
    fi
    [[ -s $shot ]] || fail "load test ($name): screenshot missing"
    echo "load ($name): OK (no QML messages from $id in ${SECONDS_TO_RUN}s)"
}

step_load() {
    say "load: plasmoidviewer -a $PACKAGE (${SECONDS_TO_RUN}s per pass)"
    [[ -f $PACKAGE/metadata.json ]] || {
        [[ $PACKAGE != build/plasma5 ]] || need_plasma5_tool load
        fail "no package at $PACKAGE (run the build step)"
    }
    local pkg variants
    pkg=$(readlink -f "$PACKAGE")
    # Desktop containment: the full representation shown inline.
    load_pass desktop "$pkg" "$SCENARIO" -s 1200x850
    # Panel form factor: the compact representation (CompactIndicator), its
    # tooltip bindings and the setAction context actions.
    load_pass panel "$pkg" "$SCENARIO" -f horizontal -l topedge -s 1000x700
    variants=$(mktemp -d)
    # Three grouping levels (popup-grouping IT-304): nested header rows. It also starts
    # with a section collapsed by an older version, which main.qml imports once.
    config_variant "$pkg" "$variants/grouped" groupBy=repo,status,type collapsedSections=waiting
    load_pass grouped "$variants/grouped" "$SCENARIO" -s 1200x850
    local written=$OUT/plasmoidviewer-grouped.appletsrc
    grep -qx 'collapsedGroups=status:waiting' "$written" && grep -qx 'collapsedSections=' "$written" \
        || fail "load test (grouped): collapsedSections was not imported: $(grep -s '^collapsed' "$written" || echo 'no keys written')"
    # Popup states whose height bindings read layouts with wrapping text (Qt 5.15
    # reports binding loops there that the default state does not show): a
    # type filter that hides items (the "N hidden by filters" banner over
    # the list), and a first load that fails (the error placeholder).
    config_variant "$pkg" "$variants/banner" filterTypes=issue
    load_pass banner "$variants/banner" "$SCENARIO" -s 1200x850
    load_pass error "$pkg" offline -s 1200x850
    rm -rf "$variants"
}

step_config() {
    # IT-205: Plasma 5.27's plasmoidviewer has no option to open the applet
    # configuration dialog, so docker/plasma5/config-smoke.sh loads every page
    # listed in contents/config/config.qml with Qt5 qmltestrunner and stubbed
    # Plasmoid/configuration modules; it exits non-zero on any QML error.
    say "config: per-page config smoke test ($PACKAGE)"
    local hook=docker/plasma5/config-smoke.sh
    [[ -x $hook ]] || fail "$hook is missing or not executable"
    [[ -f $PACKAGE/metadata.json ]] || fail "no package at $PACKAGE (run the build step)"
    "$hook" "$(readlink -f "$PACKAGE")"
}

steps=("$@")
((${#steps[@]})) || steps=("${ALL_STEPS[@]}")
for s in "${steps[@]}"; do
    [[ " ${ALL_STEPS[*]} " == *" $s "* ]] || { echo "usage: run-checks.sh [${ALL_STEPS[*]}]..." >&2; exit 2; }
done
say "steps: ${steps[*]} (log: ${LOG#"$ROOT"/})"
for s in "${steps[@]}"; do
    current=$s
    "step_$s"
done
current=""
say "all steps passed: ${steps[*]}"
