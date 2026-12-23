.pragma library
// View filters (ADR-003): pure functions over the snapshot `items`. They only
// narrow the popup list; the icon counts, notifications and sounds never see
// them. The backend learns about them only through `seen-all --except`.
// No Qt calls, so Qt Quick Test covers it (tests/qml/tst_filters.qml).
//
// A filter set is {types, relations, sections, reasons, repos}: each a list of
// accepted values, empty meaning "all". Values inside a group are OR-ed, the
// groups are AND-ed. The text search is separate and never persisted.

var GROUPS = ["types", "relations", "sections", "reasons", "repos"];
// KConfig key (contents/config/main.xml) per group.
var CONFIG_KEYS = {
    types: "filterTypes",
    relations: "filterRelations",
    sections: "filterSections",
    reasons: "filterReasons",
    repos: "filterRepos"
};
var SECTIONS = ["needs_me", "changed", "waiting"];

function _list(value) {
    if (value === null || value === undefined)
        return [];
    if (typeof value === "string")
        return value === "" ? [] : value.split(",");
    if (typeof value.length !== "number")
        return [];
    var out = [];
    for (var i = 0; i < value.length; ++i) {
        var text = String(value[i]).trim();
        if (text !== "" && out.indexOf(text) < 0)
            out.push(text);
    }
    return out;
}

// Filter set with every group present (missing groups are empty).
function normalize(filters) {
    var out = {};
    for (var i = 0; i < GROUPS.length; ++i)
        out[GROUPS[i]] = _list(filters ? filters[GROUPS[i]] : null);
    return out;
}

// Filter set from Plasmoid.configuration (QStringList values arrive as sequences).
function fromConfig(config) {
    var raw = {};
    for (var i = 0; i < GROUPS.length; ++i)
        raw[GROUPS[i]] = config ? config[CONFIG_KEYS[GROUPS[i]]] : null;
    return normalize(raw);
}

// True when any persisted view filter is set (the filter button's active dot).
function isActive(filters) {
    var f = normalize(filters);
    for (var i = 0; i < GROUPS.length; ++i) {
        if (f[GROUPS[i]].length > 0)
            return true;
    }
    return false;
}

function _anyIn(values, accepted) {
    for (var i = 0; i < values.length; ++i) {
        if (accepted.indexOf(values[i]) >= 0)
            return true;
    }
    return false;
}

// `acme` accepts every acme/* repo; `acme/api` accepts that repo only.
function repoMatches(repo, entries) {
    var full = String(repo || "").toLowerCase();
    var owner = full.split("/")[0];
    for (var i = 0; i < entries.length; ++i) {
        var entry = String(entries[i]).toLowerCase();
        if (entry.indexOf("/") >= 0 ? entry === full : entry === owner)
            return true;
    }
    return false;
}

// Case-insensitive substring search over the title, `owner/repo#number` and author.
function searchMatches(item, text) {
    var needle = String(text || "").trim().toLowerCase();
    if (needle === "")
        return true;
    var hay = [item.title || "", (item.repo || "") + "#" + String(item.number), item.author || ""]
        .join("\n").toLowerCase();
    return hay.indexOf(needle) >= 0;
}

// True when the item passes every non-empty group (ignores the search text).
function matches(item, filters) {
    var f = normalize(filters);
    if (f.types.length > 0 && f.types.indexOf(item.kind) < 0)
        return false;
    if (f.relations.length > 0 && !_anyIn(item.relations || [], f.relations))
        return false;
    if (f.sections.length > 0 && f.sections.indexOf(item.section) < 0)
        return false;
    if (f.reasons.length > 0) {
        var codes = (item.reasons || []).map(function (r) { return r.code; });
        if (!_anyIn(codes, f.reasons))
            return false;
    }
    if (f.repos.length > 0 && !repoMatches(item.repo, f.repos))
        return false;
    return true;
}

// ---------------------------------------------------------------- sort

// Sort orders of the popup list (KConfig key `sortOrder`). Sections stay fixed
// (Needs me → Changed → Waiting on others); the order applies inside each one.
//   priority  the snapshot order: reason severity, then most recent update;
//   recent    most recent activity first (updatedAt descending);
//   oldest    waiting longest first (updatedAt ascending);
//   repo      repository A–Z (case-insensitive), then most recent;
//   created   newest created first (createdAt descending, then number descending).
var SORT_ORDERS = ["priority", "recent", "oldest", "repo", "created"];

// A known sort order, else "priority" (hand-edited or older config).
function normalizeSort(order) {
    var text = String(order || "");
    return SORT_ORDERS.indexOf(text) >= 0 ? text : "priority";
}

function _time(value) {
    var t = Date.parse(value || "");
    return isNaN(t) ? null : t;
}

// Compare two times; a missing time sorts last in either direction.
function _byTime(a, b, descending) {
    var ta = _time(a), tb = _time(b);
    if (ta === null || tb === null)
        return ta === tb ? 0 : (ta === null ? 1 : -1);
    return descending ? tb - ta : ta - tb;
}

function _compare(a, b, order) {
    switch (order) {
    case "recent":
        return _byTime(a.updatedAt, b.updatedAt, true);
    case "oldest":
        return _byTime(a.updatedAt, b.updatedAt, false);
    case "repo": {
        var ra = String(a.repo || "").toLowerCase(), rb = String(b.repo || "").toLowerCase();
        if (ra !== rb)
            return ra < rb ? -1 : 1;
        return _byTime(a.updatedAt, b.updatedAt, true);
    }
    case "created":
        return _byTime(a.createdAt, b.createdAt, true) || (Number(b.number) || 0) - (Number(a.number) || 0);
    }
    return 0; // priority: keep the snapshot order
}

// The items in section order, sorted by `order` inside each section (a new
// array; stable: ties keep the snapshot order).
function sorted(items, order) {
    var mode = normalizeSort(order);
    var rank = function (item) {
        var at = SECTIONS.indexOf(item.section);
        return at < 0 ? SECTIONS.length : at;
    };
    return (items || []).map(function (item, index) { return { item: item, index: index }; })
        .sort(function (a, b) {
            return rank(a.item) - rank(b.item) || _compare(a.item, b.item, mode) || a.index - b.index;
        })
        .map(function (entry) { return entry.item; });
}

// ---------------------------------------------------------------- apply

// Apply filters and search to the snapshot items, sorted by `sort` inside each
// section (snapshot order for "priority" or no sort). Returns:
//   visible     the items to list;
//   hidden      how many the persisted filters hide (the "N hidden by filters" banner);
//   hiddenIds   every id not listed, by filters or search (`seen-all --except`);
//   total       how many items the snapshot lists;
//   sections    {needs_me: {visible, total}, changed: …, waiting: …};
//   anyChanged  listed items with changed=true (enables Mark all as seen).
function apply(items, filters, search, sort) {
    items = sorted(items, sort);
    var f = normalize(filters);
    var out = { visible: [], hidden: 0, hiddenIds: [], total: items.length, sections: {}, anyChanged: 0 };
    for (var s = 0; s < SECTIONS.length; ++s)
        out.sections[SECTIONS[s]] = { visible: 0, total: 0 };
    for (var i = 0; i < items.length; ++i) {
        var item = items[i];
        var counts = out.sections[item.section];
        if (!counts)
            counts = out.sections[item.section] = { visible: 0, total: 0 };
        counts.total += 1;
        var passes = matches(item, f);
        if (!passes)
            out.hidden += 1;
        if (passes && searchMatches(item, search)) {
            out.visible.push(item);
            counts.visible += 1;
            if (item.changed)
                out.anyChanged += 1;
        } else {
            out.hiddenIds.push(item.id);
        }
    }
    return out;
}

// Group list with `value` toggled (a new array; the input is not modified).
function toggled(list, value) {
    var out = _list(list);
    var at = out.indexOf(value);
    if (at >= 0)
        out.splice(at, 1);
    else
        out.push(value);
    return out;
}

// Reason codes present in the data, in first-seen order, plus saved codes
// that no item carries any more: [{value, present}].
function reasonOptions(items, saved) {
    var seen = [];
    (items || []).forEach(function (item) {
        (item.reasons || []).forEach(function (r) {
            if (r.code && seen.indexOf(r.code) < 0)
                seen.push(r.code);
        });
    });
    var out = seen.map(function (code) { return { value: code, present: true }; });
    _list(saved).forEach(function (code) {
        if (seen.indexOf(code) < 0)
            out.push({ value: code, present: false });
    });
    return out;
}

// Owners and owner/repo values present in the data (each owner followed by
// its repos, sorted), plus saved values with no item, shown greyed with
// "(no items)" (US-023.EC-1): [{value, present}].
function repoOptions(items, saved) {
    var repos = {};
    (items || []).forEach(function (item) {
        if (item.repo)
            repos[String(item.repo).toLowerCase()] = String(item.repo);
    });
    var owners = {};
    Object.keys(repos).forEach(function (key) {
        var owner = repos[key].split("/")[0];
        var ownerKey = owner.toLowerCase();
        if (!owners[ownerKey])
            owners[ownerKey] = { name: owner, repos: [] };
        owners[ownerKey].repos.push(repos[key]);
    });
    var out = [];
    var present = {};
    Object.keys(owners).sort().forEach(function (ownerKey) {
        var group = owners[ownerKey];
        out.push({ value: group.name, present: true });
        present[ownerKey] = true;
        group.repos.sort(function (a, b) { return a.toLowerCase() < b.toLowerCase() ? -1 : 1; });
        group.repos.forEach(function (repo) {
            out.push({ value: repo, present: true });
            present[repo.toLowerCase()] = true;
        });
    });
    _list(saved).forEach(function (value) {
        if (!present[value.toLowerCase()])
            out.push({ value: value, present: false });
    });
    return out;
}
