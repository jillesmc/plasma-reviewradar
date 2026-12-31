.pragma library
.import "command.js" as Command
.import "filters.js" as Filters
// Pure helpers for the settings pages (configGeneral.qml, configFavorites.qml,
// configNotifications.qml): backend command lines, the API-usage hint, the repository
// suggestions and the sound source picker model.
// No Qt calls, so Qt Quick Test covers it. Wording lives in labels.js.

// GraphQL points of one full query before the first full run reports
// rate.lastCost (_spec.md Polling and limits).
var DEFAULT_FULL_COST = 14;

// Theme sounds offered by the source picker until `radar.py list-sounds` answers
// (or when it finds none); all present in the Ocean theme.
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

// `radar.py list-sounds`: the system theme sounds for the picker (no network).
function listSoundsCommand(script) {
    return "python3 " + Command.shq(script) + " list-sounds";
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

// ---------------------------------------------------------------- Favorites page

// Tracked repositories of a `state` document, A–Z; none for null or an error.
function trackedRepos(state) {
    var items = state && !state.error && state.items ? state.items : {};
    var repos = Object.keys(items).map(function (id) {
        return items[id] && items[id].node ? String(items[id].node.repo || "") : "";
    });
    return Filters.normalizeFavorites(repos).sort(function (a, b) { return a.toLowerCase() < b.toLowerCase() ? -1 : 1; });
}

// The tracked repositories to offer for the typed text: those that contain it, except
// favorites and the text itself.
function suggestions(tracked, favorites, text) {
    var typed = String(text || "").trim().toLowerCase();
    return (tracked || []).filter(function (repo) {
        var key = repo.toLowerCase();
        return key !== typed && key.indexOf(typed) >= 0 && !Filters.isFavorite(repo, favorites);
    });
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

// Picker entries for the current source: the system theme sounds (`sounds`,
// the list-sounds entries [{id, source}], or THEME_SOUNDS while that list is
// empty), then the current source when it is none of them (a hand-edited event
// id or a custom file), then "Custom file…". Each entry is
// {kind: "event"|"file"|"custom", value, id?}; `id` names a theme sound, so a
// theme sound stored as a file still reads as its name.
function soundOptions(source, cls, sounds) {
    var current = parseSource(source, cls);
    var themed = sounds && sounds.length > 0 ? sounds
        : THEME_SOUNDS.map(function (id) { return { id: id, source: eventSource(id) }; });
    var out = [];
    for (var i = 0; i < themed.length; ++i) {
        var entry = themed[i] || {};
        var option = parseSource(entry.source, cls);
        option.id = String(entry.id || "");
        if (option.id === "" || optionSource(option) !== String(entry.source))
            continue; // malformed list entry (parseSource fell back to the default)
        out.push(option);
    }
    if (optionIndex(out, source, cls) < 0)
        out.push(current.kind === "event" ? { kind: "event", value: current.value, id: current.value }
                                          : { kind: "file", value: current.value });
    out.push({ kind: CUSTOM, value: "" });
    return out;
}

// Source stored for a picker entry ("event:<id>" or "file:<path>"), or "" for "Custom file…".
function optionSource(option) {
    if (!option || option.kind === CUSTOM)
        return "";
    return option.kind === "file" ? fileSource(option.value) : eventSource(option.value);
}

// Folder the custom file dialog opens in, as a file:// URL: the current custom
// file's folder, else the sound theme folder from list-sounds, else /usr/share/sounds.
function dialogFolder(source, cls, themeFolder) {
    var current = parseSource(source, cls);
    var dir = current.kind === "file" ? current.value.slice(0, current.value.lastIndexOf("/")) : "";
    if (!dir)
        dir = themeFolder ? String(themeFolder) : "/usr/share/sounds";
    // Each segment through encodeURIComponent: encodeURI would leave "#" and "?" in place.
    return "file://" + dir.split("/").map(encodeURIComponent).join("/");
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
