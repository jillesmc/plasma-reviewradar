.pragma library
.import "filters.js" as Filters
// Single source of truth for every word the user sees. The backend sends only
// codes and parameters; this file turns them into English source strings
// through i18n()/i18nc()/i18np(), and formats times with Qt.locale().
//
// A `.pragma library` script has no QML context, so the KLocalizedContext
// translation functions are handed in through install(). Every widget instance
// and settings page in one QML engine shares this script, so each installs its
// own functions with itself as owner and uninstalls them in
// Component.onDestruction; the last installed owner that is still alive is used.
// A destroyed page or widget therefore never leaves behind functions whose QML
// context is gone (they throw "i18n is not defined").
// Without install() (unit tests) a plain %1-substitution fallback is used.

var _installed = []; // [{ owner, tr, trc, trp }], the last one is active
var _tr = null;
var _trc = null;
var _trp = null;

// Locale.ShortFormat; the Locale enum is not reachable from a library script.
var SHORT_FORMAT = 1;

function _activate() {
    var top = _installed.length ? _installed[_installed.length - 1] : null;
    _tr = top ? top.tr : null;
    _trc = top ? top.trc : null;
    _trp = top ? top.trp : null;
}

function _remove(owner) {
    _installed = _installed.filter(function (entry) { return entry.owner !== owner; });
}

// install(i18n, i18nc, i18np, owner): owner is the installing component, which calls
// uninstall(owner) when it is destroyed. Without an owner (tests) the functions
// replace every installed set; install(null, null, null) restores the fallback.
function install(tr, trc, trp, owner) {
    if (owner === undefined || owner === null)
        _installed = [];
    else
        _remove(owner);
    if (tr)
        _installed.push({ owner: owner, tr: tr, trc: trc, trp: trp });
    _activate();
}

function uninstall(owner) {
    _remove(owner);
    _activate();
}

function _subst(text, args) {
    return String(text).replace(/%(\d+)/g, function (m, n) {
        var v = args[Number(n) - 1];
        return v === undefined ? m : String(v);
    });
}

function i18n(text) {
    var args = Array.prototype.slice.call(arguments, 1);
    return _tr ? _tr.apply(null, [text].concat(args)) : _subst(text, args);
}

function i18nc(context, text) {
    var args = Array.prototype.slice.call(arguments, 2);
    return _trc ? _trc.apply(null, [context, text].concat(args)) : _subst(text, args);
}

function i18np(singular, plural, n) {
    var args = Array.prototype.slice.call(arguments, 2);
    if (_trp)
        return _trp.apply(null, [singular, plural].concat(args));
    return _subst(Number(n) === 1 ? singular : plural, args);
}

// ---------------------------------------------------------------- reasons

var NEEDS_ME_REASONS = ["review_requested", "team_review", "changes_requested", "ci_failing", "conflict",
                        "ready_to_merge", "new_comment", "assigned"];

function reasonText(reason) {
    if (!reason || !reason.code)
        return "";
    switch (reason.code) {
    case "review_requested": return i18n("Review requested");
    case "team_review": return reason.team ? i18n("Team review: @%1", reason.team) : i18n("Team review");
    case "changes_requested": return i18n("Changes requested");
    case "ci_failing": return i18n("CI failing");
    case "conflict": return i18n("Conflict");
    case "ready_to_merge": return i18n("Ready to merge");
    case "new_comment": return reason.login ? i18n("New comment by @%1", reason.login) : i18n("New comment");
    case "assigned": return i18n("Assigned");
    case "awaiting_review": return i18n("Awaiting review");
    case "checks_running": return i18n("Checks running");
    case "checking_mergeable": return i18n("Checking mergeability");
    case "awaiting_author": return i18n("Awaiting author");
    case "open": return i18n("Open");
    }
    return String(reason.code);
}

// Chip tone (mapped to a Kirigami.Theme color by the view): "negative",
// "positive" or "disabled".
function reasonTone(code) {
    if (code === "ready_to_merge")
        return "positive";
    return NEEDS_ME_REASONS.indexOf(code) >= 0 ? "negative" : "disabled";
}

function terminalText(terminal) {
    if (terminal === "MERGED")
        return i18n("Merged");
    if (terminal === "CLOSED")
        return i18n("Closed");
    return terminal ? String(terminal) : "";
}

// ---------------------------------------------------------------- changes

function checksStateText(state) {
    switch (state) {
    case "running": return i18nc("CI state", "running");
    case "failing": return i18nc("CI state", "failing");
    case "passing": return i18nc("CI state", "passing");
    case "none": return i18nc("CI state", "none");
    }
    return state ? String(state) : "?";
}

function changeText(change) {
    if (!change || !change.code)
        return "";
    switch (change.code) {
    case "new": return i18n("New");
    case "merged": return i18n("Merged");
    case "closed": return i18n("Closed");
    case "reopened": return i18n("Reopened");
    case "checks": return i18n("CI: %1 → %2", checksStateText(change.from), checksStateText(change.to));
    case "approved": return i18n("Approved");
    case "changes_requested": return i18n("Changes requested");
    case "conflict": return i18n("Conflict");
    case "conflict_resolved": return i18n("Conflict resolved");
    case "ready": return i18n("Marked ready");
    case "draft": return i18n("Converted to draft");
    case "comment": return change.login ? i18n("New comment by @%1", change.login) : i18n("New comment");
    case "review": return change.login ? i18n("New review by @%1", change.login) : i18n("New review");
    case "rerequested": return i18n("Review re-requested");
    case "snooze_ended": return i18n("Snooze ended");
    case "updated": return i18n("Updated");
    case "unseen": return i18n("Marked as unseen");
    }
    return String(change.code);
}

// Row change line: "Changed: CI: running → failing". An item the user marked
// as unseen did not change on GitHub, so its line carries no "Changed:" prefix.
function changeLine(change) {
    var text = changeText(change);
    if (!text)
        return "";
    return change.code === "unseen" ? text : i18n("Changed: %1", text);
}

// ---------------------------------------------------------------- item actions

// Row menu seen toggle: a changed item can be marked seen, a seen one can be
// marked as unseen again (revisit it later; no notification).
function seenToggleText(changed) {
    return changed ? i18n("Mark seen") : i18n("Mark as unseen");
}

// Popup sort orders (Filters.SORT_ORDERS), as shown in the View panel.
function sortText(order) {
    switch (order) {
    case "priority": return i18n("Priority");
    case "recent": return i18n("Most recent activity");
    case "oldest": return i18n("Waiting longest");
    case "repo": return i18n("Repository (A–Z)");
    case "created": return i18n("Newest created");
    }
    return order ? String(order) : "";
}

// Snooze choices of the row menu (US-026.AC-1), keyed like Command.SNOOZE_FLAGS.
function snoozeText(kind) {
    switch (kind) {
    case "1h": return i18n("1 hour");
    case "4h": return i18n("4 hours");
    case "tomorrow": return i18n("Tomorrow (09:00)");
    case "change": return i18n("Until it changes");
    }
    return kind ? String(kind) : "";
}

// Transient confirmation after a copy action ("link" or "checkout").
function copiedText(kind) {
    return kind === "checkout" ? i18n("Checkout command copied") : i18n("Link copied");
}

// One row of the Muted settings page: "acme/api#41 · Title".
function mutedText(entry) {
    return i18nc("muted item: repository#number · title", "%1#%2 · %3", entry.repo, String(entry.number), entry.title);
}

// ---------------------------------------------------------------- sections

function sectionText(section) {
    switch (section) {
    case "needs_me": return i18n("Needs me");
    case "changed": return i18n("Changed");
    case "waiting": return i18n("Waiting on others");
    }
    return section ? String(section) : "";
}

function relationText(relation) {
    switch (relation) {
    case "authored": return i18n("authored");
    case "review_requested": return i18n("review requested");
    case "team_requested": return i18n("team review requested");
    case "reviewed": return i18n("reviewed");
    case "assigned": return i18n("assigned");
    }
    return relation ? String(relation) : "";
}

function truncatedText(entry) {
    return i18n("Showing %1 of %2 items (%3)", entry.shown, entry.total, relationText(entry.relation));
}

// ---------------------------------------------------------------- grouping

// In:  a grouping dimension (Filters.DIMENSIONS) or "none".
// Out: its name in the View panel and button.
function dimensionText(dimension) {
    switch (dimension) {
    case "none": return i18nc("no grouping at this level", "None");
    case "status": return i18n("Status");
    case "repo": return i18n("Repository");
    case "owner": return i18n("Organization");
    case "reason": return i18n("Reason");
    case "relation": return i18n("Relation");
    case "type": return i18n("Type");
    }
    return dimension ? String(dimension) : "";
}

function _noValueText(dimension) {
    switch (dimension) {
    case "status": return i18n("No status");
    case "repo": return i18n("No repository");
    case "owner": return i18n("No organization");
    case "reason": return i18n("No reason");
    case "relation": return i18n("No relation");
    case "type": return i18n("No type");
    }
    return "";
}

// In:  `dimension` and `value` of a header entry of Filters.apply().
// Out: the group name, "No reason" and the like for the empty value.
function groupText(dimension, value) {
    if (value === undefined || value === null || value === "")
        return _noValueText(dimension);
    switch (dimension) {
    case "status": return sectionText(value);
    case "reason": return reasonText({ code: value });
    case "relation":
        switch (value) {
        case "authored": return i18n("Authored");
        case "review_requested": return i18n("Review requested");
        case "team_requested": return i18n("Team review requested");
        case "reviewed": return i18n("Reviewed");
        case "assigned": return i18n("Assigned");
        }
        break;
    case "type":
        switch (value) {
        case "pr": return i18n("PRs");
        case "issue": return i18n("Issues");
        }
        break;
    }
    return String(value);
}

// In:  a header entry of Filters.apply() and its grouping.
// Out: the name the header shows: "api" for acme/api below its owner, else groupText().
function headerText(entry, groupBy) {
    var text = groupText(entry.dimension, entry.value);
    return entry.dimension === "repo" && Filters.ownerAboveRepo(groupBy) ? _repoName(text) : text;
}

// ---------------------------------------------------------------- rows

// "api" of "acme/api".
function _repoName(repo) {
    return String(repo).split("/").slice(1).join("/") || String(repo);
}

// "acme/api#41", the full reference of an item.
function itemRefText(item) {
    return i18nc("repository and item number", "%1#%2", item.repo, String(item.number));
}

// "#41", the text before the title of a row.
function itemNumberText(item) {
    return i18nc("item number", "#%1", String(item.number));
}

// In:  a snapshot item and the grouping of the list.
// Out: the part of its repository that no header says, the line above the title:
//      "acme/api", "api" below its owner, "" below its repository.
function itemRepoText(item, groupBy) {
    if (Filters.groupsBy(groupBy, "repo"))
        return "";
    var repo = String(item.repo || "");
    return Filters.groupsBy(groupBy, "owner") ? _repoName(repo) : repo;
}

// In:  a snapshot item and the grouping of the list.
// Out: its reason chips, [{text, tone, inHeader}]. inHeader: a header above the item
//      says exactly the same, so the row leaves the chip out.
function reasonChips(item, groupBy) {
    var said = Filters.headerReasons(item, groupBy);
    return (item.reasons || []).map(function (reason, index) {
        var text = reasonText(reason);
        return { text: text, tone: reasonTone(reason.code),
                 inHeader: said.indexOf(index) >= 0 && text === groupText("reason", reason.code) };
    });
}

// View button tooltip / accessible description: "View: Status → Repository · Priority".
// In:  a grouping from Filters.normalizeGroupBy() and a sort order.
function viewButtonText(groupBy, order) {
    var names = (groupBy || []).filter(function (dimension) { return dimension !== "none"; }).map(dimensionText);
    return i18nc("view button: grouping · sort order", "View: %1 · %2",
                 names.length > 0 ? names.join(" → ") : i18n("No grouping"), sortText(order));
}

// ---------------------------------------------------------------- view filters and scope

// Group header as announced by a screen reader; `level` counts from 0.
function groupHeaderText(title, count, level, collapsed) {
    return collapsed
        ? i18np("%2, %1 item, level %3, collapsed", "%2, %1 items, level %3, collapsed", count, title, level + 1)
        : i18np("%2, %1 item, level %3, expanded", "%2, %1 items, level %3, expanded", count, title, level + 1);
}

// Group header count: "5", or "2/5" while view filters or the search hide some (US-023.AC-3).
function sectionCountText(visible, total) {
    var v = Number(visible || 0).toLocaleString(Qt.locale(), "f", 0);
    if (total === undefined || total === null || Number(total) === Number(visible))
        return v;
    return i18nc("section count: visible/total", "%1/%2", v, Number(total).toLocaleString(Qt.locale(), "f", 0));
}

// Banner over a list that is not complete. `cause` is Filters.hiddenCause().
function hiddenText(count, cause) {
    switch (cause) {
    case "favorites":
        return i18np("%1 hidden, not in your favorites", "%1 hidden, not in your favorites", count);
    case "both":
        return i18np("%1 hidden by favorites and filters", "%1 hidden by favorites and filters", count);
    }
    return i18np("%1 hidden by filters", "%1 hidden by filters", count);
}

// Message in place of a list with no item left, by star, filters or search.
function noMatchesText(cause, search) {
    return cause === "favorites" && String(search || "").trim() === ""
        ? i18n("No items in your favorite repositories") : i18n("No items match your filters");
}

// Star button tooltip.
function starText(favoritesOnly) {
    return favoritesOnly ? i18n("Showing only favorites") : i18n("Show only favorites");
}

function noFavoritesText() {
    return i18n("No favorites yet. Open the menu of an item and choose Add to favorites.");
}

// Row menu entry of a repository.
function favoriteToggleText(repo, isFavorite) {
    return isFavorite ? i18n("Remove %1 from favorites", repo) : i18n("Add %1 to favorites", repo);
}

// Mark-all confirmation (US-009.AC-1): "Marked 6 seen · 3 not shown, not affected".
function markedAllText(marked, hidden) {
    var text = i18np("Marked %1 seen", "Marked %1 seen", marked);
    if (hidden > 0)
        text += " · " + i18np("%1 not shown, not affected", "%1 not shown, not affected", hidden);
    return text;
}

// Footer silenced counts (US-022.AC-4), zero counts left out: [{key, text}].
function silencedParts(counts) {
    counts = counts || {};
    var out = [];
    if (counts.out_of_scope)
        out.push({ key: "out_of_scope", text: i18np("%1 out of scope", "%1 out of scope", counts.out_of_scope) });
    if (counts.snoozed)
        out.push({ key: "snoozed", text: i18np("%1 snoozed", "%1 snoozed", counts.snoozed) });
    if (counts.muted)
        out.push({ key: "muted", text: i18np("%1 muted", "%1 muted", counts.muted) });
    return out;
}

// One entry of the footer's snoozed list (silenced.snoozed from the snapshot):
// "acme/web#310 · Flaky login test · until 22:00". A snooze ending on another
// day shows its date too; an until-change snooze has no instant.
function snoozedEntryText(entry, nowMs) {
    entry = entry || {};
    var ref = (entry.repo || "") + "#" + (entry.number || "");
    var title = entry.title || "";
    var d = _date(entry.until);
    if (!d)
        return i18nc("snoozed list entry: owner/repo#number, title", "%1 · %2 · until it changes", ref, title);
    var when = _sameDay(d, new Date(nowMs)) ? formatTime(entry.until) : formatDateTime(entry.until);
    return i18nc("snoozed list entry: owner/repo#number, title, end time", "%1 · %2 · until %3", ref, title, when);
}

// ---------------------------------------------------------------- summaries

function summaryTitle(summary) {
    if (!summary)
        return "";
    if (summary.kind === "catch_up")
        return i18n("While you were away");
    var counts = summary.counts || {};
    var n = (counts.needs_me || 0) + (counts.changed || 0) + (counts.waiting || 0);
    if ((counts.needs_me || 0) === n)
        return i18np("%1 item needs you", "%1 items need you", n);
    return i18np("%1 item updated", "%1 items updated", n);
}

function countsText(counts) {
    var parts = [];
    if (counts.needs_me)
        parts.push(i18np("%1 needs you", "%1 need you", counts.needs_me));
    if (counts.changed)
        parts.push(i18np("%1 changed", "%1 changed", counts.changed));
    if (counts.waiting)
        parts.push(i18np("%1 waiting", "%1 waiting", counts.waiting));
    return parts.join(i18nc("list separator", ", "));
}

function summaryBody(summary) {
    return summary ? countsText(summary.counts || {}) : "";
}

// Panel tooltip line: always the three numbers, so the badge and the dot are
// explained in words, and what waits on others is told (never color alone).
function tooltipCounts(counts) {
    counts = counts || {};
    return [i18np("%1 needs you", "%1 need you", counts.needs_me || 0),
            i18np("%1 changed", "%1 changed", counts.anyChanged || 0),
            i18np("%1 waiting", "%1 waiting", counts.waiting || 0)].join(" · ");
}

function badgeText(count) {
    count = Number(count) || 0;
    if (count <= 0)
        return "";
    return count > 99 ? i18nc("badge count cap", "99+") : Number(count).toLocaleString(Qt.locale(), "f", 0);
}

// ---------------------------------------------------------------- times

function _date(iso) {
    if (!iso)
        return null;
    var d = new Date(iso);
    return isNaN(d.getTime()) ? null : d;
}

function formatTime(iso) {
    var d = _date(iso);
    return d ? d.toLocaleTimeString(Qt.locale(), SHORT_FORMAT) : "";
}

function formatDateTime(iso) {
    var d = _date(iso);
    return d ? d.toLocaleString(Qt.locale(), SHORT_FORMAT) : "";
}

function _sameDay(a, b) {
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

// Compact age for rows: "now", "3m", "2h", "Yesterday", or a short date.
function relativeTime(iso, nowMs) {
    var d = _date(iso);
    if (!d)
        return "";
    var now = new Date(nowMs);
    var minutes = Math.floor((now.getTime() - d.getTime()) / 60000);
    if (minutes < 1)
        return i18nc("age of an item", "now");
    if (minutes < 60)
        return i18nc("age in minutes, compact", "%1m", minutes);
    if (minutes < 24 * 60 && _sameDay(d, now))
        return i18nc("age in hours, compact", "%1h", Math.floor(minutes / 60));
    var yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    if (_sameDay(d, yesterday))
        return i18n("Yesterday");
    if (minutes < 24 * 60)
        return i18nc("age in hours, compact", "%1h", Math.floor(minutes / 60));
    return d.toLocaleDateString(Qt.locale(), SHORT_FORMAT);
}

// Footer and tooltip freshness: "Updated 1 minute ago".
function updatedText(iso, nowMs) {
    var d = _date(iso);
    if (!d)
        return "";
    var minutes = Math.floor((nowMs - d.getTime()) / 60000);
    if (minutes < 1)
        return i18n("Updated just now");
    if (minutes < 60)
        return i18np("Updated %1 minute ago", "Updated %1 minutes ago", minutes);
    var hours = Math.floor(minutes / 60);
    if (hours < 24)
        return i18np("Updated %1 hour ago", "Updated %1 hours ago", hours);
    return i18n("Updated %1", formatDateTime(iso));
}

function apiText(rate, nextPollAt) {
    var parts = [];
    if (rate && rate.remaining !== null && rate.remaining !== undefined && rate.limit)
        parts.push(i18n("API %1/%2", Number(rate.remaining).toLocaleString(Qt.locale(), "f", 0),
                        Number(rate.limit).toLocaleString(Qt.locale(), "f", 0)));
    if (nextPollAt)
        parts.push(i18n("next check %1", formatTime(nextPollAt)));
    return parts.join(" · ");
}

function accountText(account, host) {
    if (!account)
        return host || "";
    return i18nc("account and host", "@%1 · %2", account, host);
}

// ---------------------------------------------------------------- errors

function errorText(error, host) {
    if (!error || !error.code)
        return "";
    switch (error.code) {
    case "gh_missing": return i18n("GitHub CLI not found");
    case "gh_unauthenticated": return i18n("Not signed in to GitHub (%1)", host || "github.com");
    case "offline":
        return error.cachedAt ? i18n("Offline — showing data from %1", formatTime(error.cachedAt)) : i18n("Offline");
    case "rate_limited":
        return error.retryAt ? i18n("GitHub rate limit reached — resumes at %1", formatTime(error.retryAt))
                             : i18n("GitHub rate limit reached");
    case "secondary_rate_limit":
        return error.retryAt ? i18n("GitHub asked us to slow down — retrying at %1", formatTime(error.retryAt))
                             : i18n("GitHub asked us to slow down");
    case "api_error": return error.detail ? i18n("GitHub error: %1", error.detail) : i18n("GitHub error");
    case "backend_crashed": return i18n("Review Radar backend failed — see logs");
    }
    return String(error.code);
}

function loginCommand(host) {
    return "gh auth login --hostname " + (host || "github.com");
}

// Banner under the popup header (_uiux S3) for an error carried with cached
// data: {type: "error"|"warning", text, action: "retry"|"copy_login"|""}, or
// null when there is nothing to show. Offline and rate limits are warnings.
function errorBanner(error, host) {
    if (!error || !error.code)
        return null;
    var text = errorText(error, host);
    switch (error.code) {
    case "offline": return { type: "warning", text: text, action: "retry" };
    case "rate_limited":
    case "secondary_rate_limit": return { type: "warning", text: text, action: "" };
    case "gh_missing": return { type: "error", text: i18n("%1. %2", text, i18n("Install the gh package")), action: "" };
    case "gh_unauthenticated": return { type: "error", text: text, action: "copy_login" };
    }
    return { type: "error", text: text, action: "retry" };
}

// Footer line while the backend stretches the full interval (US-032.AC-1).
function lowBudgetText(rate) {
    if (!rate || rate.mode !== "low_budget")
        return "";
    return rate.resetAt ? i18n("Low API budget — slowing down until %1", formatTime(rate.resetAt))
                        : i18n("Low API budget — slowing down");
}

// Tooltip of the disabled refresh button inside an exhausted-limit window (US-032.AC-2).
function refreshBlockedText(resetAt) {
    return resetAt ? i18n("Rate limit — resumes at %1", formatTime(resetAt)) : i18n("Rate limit reached");
}

// ---------------------------------------------------------------- KDE popups

// Per-item popup title (_uiux S10): the reason, or the change summary for
// a became_changed popup (US-017.AC-4).
function popupTitle(popup) {
    if (!popup)
        return "";
    if (popup.transition === "became_changed")
        return changeText(popup.change) || i18n("Changed");
    return reasonText(popup.reason) || sectionText(popup.transition === "entered_waiting" ? "waiting" : "needs_me");
}

// Per-item popup body: "acme/api#41 · Add retry to uploader".
function popupBody(item) {
    if (!item)
        return "";
    return i18nc("notification body: owner/repo, number, title", "%1#%2 · %3", item.repo, item.number, item.title);
}

// ---------------------------------------------------------------- settings pages

// Interval in words: "3 min" when it is whole minutes, else "90 seconds".
function intervalText(seconds) {
    seconds = Math.max(0, Math.round(Number(seconds) || 0));
    if (seconds >= 60 && seconds % 60 === 0)
        return i18nc("interval in whole minutes", "%1 min", seconds / 60);
    return i18np("%1 second", "%1 seconds", seconds);
}

// General page hint under the full refresh interval (US-035.AC-2).
function apiHintText(points) {
    return i18np("≈ %1 API point per hour", "≈ %1 API points per hour",
                 Number(points).toLocaleString(Qt.locale(), "f", 0));
}

// General page note for the notifications_unavailable warning (US-031.EC-1).
function fastChecksUnavailableText(fullInterval) {
    return i18n("Fast checks unavailable for this login; updating every %1", intervalText(fullInterval));
}

// Source picker name of a theme sound event id (the id itself when unknown).
function soundEventText(id) {
    switch (id) {
    case "message-attention": return i18n("Attention");
    case "message-new-instant": return i18n("New message");
    case "message-sent-instant": return i18n("Message sent");
    case "message-highlight": return i18n("Highlight");
    case "message-new-email": return i18n("New email");
    case "dialog-information": return i18n("Information");
    case "dialog-warning": return i18n("Warning");
    case "completion-success": return i18n("Completed");
    case "outcome-success": return i18n("Success");
    case "bell": return i18n("Bell");
    }
    // Any other theme sound: its file name in words ("phone-incoming-call" -> "Phone incoming call").
    var words = String(id || "").replace(/[-_.]+/g, " ").trim();
    return words ? words.charAt(0).toUpperCase() + words.slice(1) : "";
}
