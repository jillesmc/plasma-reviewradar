.pragma library
// Pure helpers for talking to contents/code/radar.py through the executable
// engine: shell quoting, command lines, the --settings JSON, snapshot
// ordering and the tick gate. No Qt calls, so Qt Quick Test covers it.

// Every KConfig key of contents/config/main.xml (group General). The backend
// receives them all as one --settings JSON object (_dx.md CLI › poll).
var SETTINGS_KEYS = [
    "ghHost", "notificationsInterval", "fullInterval",
    "includeTeamRequests", "includeDrafts", "includeAssigned", "excludedRepos", "botsAsHumans",
    "notifyNeedsMe", "notifyChanged", "notifyWaiting",
    "soundNeedsMe", "soundChanged", "soundWaiting",
    "soundNeedsMeSource", "soundChangedSource", "soundWaitingSource",
    "filterTypes", "filterRelations", "filterSections", "filterReasons", "filterRepos",
    "collapsedSections"
];

// POSIX single-quote quoting: the command string goes through `sh -c`.
function shq(value) {
    return "'" + String(value).replace(/'/g, "'\\''") + "'";
}

// Plain JS value for a KConfig value (QStringList arrives as a sequence).
function plain(value) {
    if (value === null || value === undefined)
        return value;
    if (typeof value === "string" || typeof value === "number" || typeof value === "boolean")
        return value;
    if (typeof value.length === "number")
        return Array.prototype.slice.call(value).map(function (v) { return String(v); });
    return value;
}

function settingsObject(config) {
    var out = {};
    for (var i = 0; i < SETTINGS_KEYS.length; ++i) {
        var key = SETTINGS_KEYS[i];
        var value = config ? config[key] : undefined;
        if (value !== undefined)
            out[key] = plain(value);
    }
    return out;
}

function _base(script, verb, host, instance, settings) {
    return ["python3", shq(script), verb,
            "--host", shq(host || "github.com"),
            "--instance", shq(instance),
            "--settings", shq(JSON.stringify(settings || {}))];
}

function pollCommand(script, host, instance, settings, force) {
    var parts = _base(script, "poll", host, instance, settings);
    if (force)
        parts.push("--force");
    return parts.join(" ");
}

// verb: "seen" (ids required) or "seen-all" (ids are the --except list).
function actCommand(script, host, instance, settings, verb, ids) {
    var parts = _base(script, "act", host, instance, settings);
    parts.push(verb);
    ids = ids || [];
    if (verb === "seen-all") {
        if (ids.length > 0) {
            parts.push("--except");
            for (var i = 0; i < ids.length; ++i)
                parts.push(shq(ids[i]));
        }
    } else {
        for (var j = 0; j < ids.length; ++j)
            parts.push(shq(ids[j]));
    }
    return parts.join(" ");
}

// Safety invariant 4: apply a snapshot only when its seq is newer.
function shouldApply(lastSeq, snapshotSeq) {
    if (typeof snapshotSeq !== "number" || isNaN(snapshotSeq))
        return false;
    return snapshotSeq > lastSeq;
}

// A tick polls only when the snapshot's nextPollAt has passed, unless forced.
function isDue(nextPollAt, nowMs, force) {
    if (force || !nextPollAt)
        return true;
    var due = Date.parse(nextPollAt);
    return isNaN(due) || due <= nowMs;
}

// Result of one executable-engine run → {snapshot} or {error} (backend_crashed).
function parseResult(data) {
    var code = data ? data["exit code"] : undefined;
    var stderr = data && data["stderr"] ? String(data["stderr"]).trim() : "";
    if (code !== 0)
        return { error: { code: "backend_crashed", detail: stderr || ("exit code " + code) } };
    try {
        var snap = JSON.parse(data["stdout"]);
        if (!snap || typeof snap !== "object" || Array.isArray(snap))
            throw new Error("not an object");
        return { snapshot: snap };
    } catch (e) {
        return { error: { code: "backend_crashed", detail: String(e) } };
    }
}
