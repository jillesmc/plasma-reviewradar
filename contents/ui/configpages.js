.pragma library
.import "command.js" as Command
// Pure helpers for the settings pages (configGeneral.qml, configNotifications.qml):
// backend command lines, the API-usage hint and the sound source picker model.
// No Qt calls, so Qt Quick Test covers it. Wording lives in labels.js.

// GraphQL points of one full query before the first full run reports
// rate.lastCost (_spec.md Polling and limits).
var DEFAULT_FULL_COST = 14;

// Theme sounds offered by the source picker (all present in the Ocean theme).
var THEME_SOUNDS = [
    "message-attention", "message-new-instant", "message-sent-instant", "message-highlight",
    "message-new-email", "dialog-information", "dialog-warning", "completion-success",
    "outcome-success", "bell"
];

var CUSTOM = "custom"; // picker entry that opens the file dialog
var EVENT_ID = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

// ---------------------------------------------------------------- backend

// `radar.py state`: the raw state of this widget instance (read-only, no lock,
// no network once the account is known). The General page reads rate.lastCost
// and notifications.unavailable from it.
function stateCommand(script, host, instance) {
    return ["python3", Command.shq(script), "state",
            "--host", Command.shq(host || "github.com"),
            "--instance", Command.shq(instance)].join(" ");
}

// `radar.py check-sound` for a class's source: --file validates a custom file,
// any other source only asks whether a player is installed.
function checkSoundCommand(script, source, cls) {
    var parsed = parseSource(source, cls);
    var arg = parsed.kind === "file" ? "--file " + Command.shq(parsed.value) : "--event " + Command.shq(parsed.value);
    return "python3 " + Command.shq(script) + " check-sound " + arg;
}

// Parsed stdout of a one-shot executable run, or null (non-zero exit, bad JSON).
function parseJson(data) {
    if (!data || data["exit code"] !== 0)
        return null;
    try {
        var value = JSON.parse(data["stdout"]);
        return value && typeof value === "object" && !Array.isArray(value) ? value : null;
    } catch (e) {
        return null;
    }
}

// ---------------------------------------------------------------- General page

// rate.lastCost of the last full run in a state file, or null when unknown.
function lastCost(state) {
    var cost = state && state.rate ? Number(state.rate.lastCost) : NaN;
    return isFinite(cost) && cost > 0 ? cost : null;
}

// ≈ API points per hour spent by full refreshes: round(cost × 3600 / fullInterval).
function pointsPerHour(cost, fullInterval) {
    var c = Number(cost) > 0 ? Number(cost) : DEFAULT_FULL_COST;
    var interval = Math.max(1, Number(fullInterval) || 1);
    return Math.round(c * 3600 / interval);
}

// The last snapshot warned notifications_unavailable (persisted in state).
function fastChecksUnavailable(state) {
    return !!(state && state.notifications && state.notifications.unavailable);
}

// Command that grants the token the notifications scope (fast checks).
function refreshScopeCommand(host) {
    var h = String(host || "").trim();
    return "gh auth refresh -s notifications" + (h && h !== "github.com" ? " --hostname " + h : "");
}

// ---------------------------------------------------------------- Notifications page

// {kind: "event"|"file", value} for an "event:<id>" / "file:<abs path>" source.
// Anything malformed reads as the class's default theme sound, like the player.
function parseSource(source, cls) {
    var text = String(source || "");
    var colon = text.indexOf(":");
    var kind = colon > 0 ? text.slice(0, colon) : "";
    var value = colon > 0 ? text.slice(colon + 1).trim() : "";
    if (kind === "file" && value.charAt(0) === "/")
        return { kind: "file", value: value };
    if (kind === "event" && EVENT_ID.test(value))
        return { kind: "event", value: value };
    return { kind: "event", value: Command.SOUND_DEFAULTS[cls] || Command.SOUND_DEFAULTS.needs_me };
}

function eventSource(id) {
    return "event:" + id;
}

function fileSource(path) {
    return "file:" + path;
}

// Local path of a file:// URL from FileDialog.
function localPath(url) {
    var text = String(url || "");
    return text.indexOf("file://") === 0 ? decodeURIComponent(text.slice(7)) : text;
}

function baseName(path) {
    var text = String(path || "");
    return text.slice(text.lastIndexOf("/") + 1);
}

// Picker entries for the current source: the theme sounds (plus a hand-edited
// event id not in the list), the current custom file, then "Custom file…".
// Each entry is {kind: "event"|"file"|"custom", value}.
function soundOptions(source, cls) {
    var current = parseSource(source, cls);
    var out = [];
    for (var i = 0; i < THEME_SOUNDS.length; ++i)
        out.push({ kind: "event", value: THEME_SOUNDS[i] });
    if (current.kind === "event" && THEME_SOUNDS.indexOf(current.value) < 0)
        out.push({ kind: "event", value: current.value });
    if (current.kind === "file")
        out.push({ kind: "file", value: current.value });
    out.push({ kind: CUSTOM, value: "" });
    return out;
}

// Index of the current source in soundOptions(source, cls).
function optionIndex(options, source, cls) {
    var current = parseSource(source, cls);
    for (var i = 0; i < options.length; ++i) {
        if (options[i].kind === current.kind && options[i].value === current.value)
            return i;
    }
    return -1;
}
