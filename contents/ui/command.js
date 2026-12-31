.pragma library
// Pure helpers for talking to contents/code/radar.py through the executable
// engine: shell quoting, command lines, the --settings JSON, snapshot
// ordering and the tick gate. No Qt calls, so Qt Quick Test covers it.

// KConfig keys of contents/config/main.xml sent to the backend as one --settings
// JSON object (_dx.md CLI › poll): all but the popup's own grouping, collapse state
// and favorites (groupBy, collapsedGroups, the legacy collapsedSections,
// favoriteRepos and favoritesOnly).
var SETTINGS_KEYS = [
    "ghHost", "notificationsInterval", "fullInterval",
    "includeTeamRequests", "includeDrafts", "includeAssigned", "excludedRepos", "botsAsHumans",
    "notifyNeedsMe", "notifyChanged", "notifyWaiting",
    "soundNeedsMe", "soundChanged", "soundWaiting",
    "soundNeedsMeSource", "soundChangedSource", "soundWaitingSource",
    "filterTypes", "filterRelations", "filterSections", "filterReasons", "filterRepos",
    "sortOrder"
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

// `act snooze` flag per menu choice (_dx.md CLI › act).
var SNOOZE_FLAGS = { "1h": "--for 1h", "4h": "--for 4h", "tomorrow": "--until-tomorrow", "change": "--until-change" };

// `act` verbs the widget sends (_dx.md CLI › act); anything else builds nothing.
var ACT_VERBS = ["seen", "seen-all", "unseen", "snooze", "mute", "unmute"];

// verb: "seen" or "unseen" (ids required), "seen-all" (ids are the --except
// list), "snooze" (one id; snooze is a SNOOZE_FLAGS key), "mute" or "unmute"
// (one id). Every id goes through shq().
function actCommand(script, host, instance, settings, verb, ids, snooze) {
    if (ACT_VERBS.indexOf(verb) < 0)
        return "";
    var parts = _base(script, "act", host, instance, settings);
    parts.push(verb);
    ids = ids || [];
    if (verb === "snooze") {
        if (!SNOOZE_FLAGS[snooze])
            return "";
        parts.push(shq(ids[0]), SNOOZE_FLAGS[snooze]);
    } else if (verb === "seen-all") {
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

// `state` (raw state file): the Muted settings page reads its muted entries.
function stateCommand(script, host, instance) {
    return ["python3", shq(script), "state", "--host", shq(host || "github.com"), "--instance", shq(instance)].join(" ");
}

// Muted entries of a `state` document: [{id, repo, number, title}], by repo then number.
function mutedEntries(state) {
    var items = state && state.items ? state.items : {};
    var out = [];
    for (var id in items) {
        var entry = items[id];
        if (entry && entry.muted && entry.node)
            out.push({ id: id, repo: String(entry.node.repo || ""), number: Number(entry.node.number) || 0,
                       title: String(entry.node.title || "") });
    }
    out.sort(function (a, b) { return a.repo < b.repo ? -1 : a.repo > b.repo ? 1 : a.number - b.number; });
    return out;
}

// Text for "Copy checkout command" (US-029), or null when the item is not a PR.
// github.com: `gh pr checkout 41 -R acme/api`. Any other host: the PR URL form
// (`gh pr checkout https://ghe.acme.io/acme/api/pull/41`), which carries the
// host itself, so the command needs no --hostname or GH_HOST (US-029.EC-2).
function checkoutCommand(item, host) {
    if (!item || item.kind !== "pr" || !item.repo || !item.number)
        return null;
    var h = String(host || "github.com").trim().toLowerCase() || "github.com";
    if (h === "github.com")
        return "gh pr checkout " + item.number + " -R " + item.repo;
    var url = item.url ? String(item.url) : "https://" + h + "/" + item.repo + "/pull/" + item.number;
    return "gh pr checkout " + url;
}

// Safety invariant 4: apply a snapshot only when its seq is newer.
function shouldApply(lastSeq, snapshotSeq) {
    if (typeof snapshotSeq !== "number" || isNaN(snapshotSeq))
        return false;
    return snapshotSeq > lastSeq;
}

// The backend stamps nextPollAt in whole seconds, read some 100 ms after the
// tick started, and accepts interval work up to SLACK_S = 1 s early
// (schedule.py). A tick less than 1 s before nextPollAt is therefore due;
// without this slack it would wait for the next tick, a whole interval later.
// More slack would only start backend runs that find nothing due yet.
var DUE_SLACK_MS = 1000;

// A tick polls only when the snapshot's nextPollAt has passed (within
// DUE_SLACK_MS), unless forced.
function isDue(nextPollAt, nowMs, force) {
    if (force || !nextPollAt)
        return true;
    var due = Date.parse(nextPollAt);
    return isNaN(due) || due <= nowMs + DUE_SLACK_MS;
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

// ---------------------------------------------------------------- events

// What one applied snapshot asks QML to announce: {popups: [{item, popup}],
// summary, sound}. Nothing on baseline, nothing for a popup whose item is not
// in the list, no sound when the snapshot reports DND (the backend already
// nulls it; this guards a stale reading). Call only for snapshots that passed
// shouldApply(), so a snapshot dropped by seq ordering never notifies.
function eventsPlan(snap) {
    var plan = { popups: [], summary: null, sound: null };
    var events = snap ? snap.events : null;
    if (!events || events.baseline)
        return plan;
    var byId = {};
    var items = snap.items || [];
    for (var i = 0; i < items.length; ++i)
        byId[items[i].id] = items[i];
    if (events.summary)
        plan.summary = events.summary;
    else {
        var popups = events.popups || [];
        for (var j = 0; j < popups.length; ++j) {
            var item = byId[popups[j].itemId];
            if (item)
                plan.popups.push({ item: item, popup: popups[j] });
        }
    }
    if (events.sound && !snap.dnd)
        plan.sound = events.sound;
    return plan;
}

// ---------------------------------------------------------------- sound

var SOUND_DEFAULTS = { needs_me: "message-attention", changed: "message-new-instant", waiting: "message-sent-instant" };
var SOUND_SOURCE_KEYS = { needs_me: "soundNeedsMeSource", changed: "soundChangedSource", waiting: "soundWaitingSource" };
var SOUND_PLAYER = "canberra-gtk-play";

// canberra-gtk-play command line for a class's source ("event:<id>" or
// "file:<path>"), detached (`&`, output discarded) so the executable engine
// returns at once. A file that fails to play falls back to the class's default
// theme sound (US-018.EC-1); a malformed source plays the default directly.
function soundCommand(source, cls) {
    var fallback = SOUND_DEFAULTS[cls] || SOUND_DEFAULTS.needs_me;
    var text = String(source || "");
    var colon = text.indexOf(":");
    var kind = colon > 0 ? text.slice(0, colon) : "";
    var value = colon > 0 ? text.slice(colon + 1).trim() : "";
    var play;
    if (kind === "file" && value.charAt(0) === "/")
        play = "{ " + SOUND_PLAYER + " -f " + shq(value) + " || " + SOUND_PLAYER + " -i " + shq(fallback) + "; }";
    else
        play = SOUND_PLAYER + " -i " + shq(kind === "event" && /^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(value) ? value : fallback);
    return play + " >/dev/null 2>&1 &";
}

// ---------------------------------------------------------------- refresh

// resetAt while the primary limit is exhausted (refresh disabled, US-032.AC-2), else "".
function refreshBlockedUntil(snap, nowMs) {
    var rate = snap ? snap.rate : null;
    if (!rate || rate.mode !== "exhausted" || !rate.resetAt)
        return "";
    var reset = Date.parse(rate.resetAt);
    return !isNaN(reset) && reset > nowMs ? rate.resetAt : "";
}
