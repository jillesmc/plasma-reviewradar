.pragma library
// View filters (ADR-003), favorites, sort order and grouping of the popup list: pure
// functions over the snapshot `items`. They only shape the popup list; the icon
// counts, notifications and sounds never see them. The backend learns about the
// filters only through `seen-all --except`.
// No Qt calls, so Qt Quick Test covers it (tests/qml/tst_filters.qml).
//
// A filter set is {types, relations, sections, reasons, repos}: each a list of
// accepted values, empty meaning "all". Values inside a group are OR-ed, the
// groups are AND-ed. The text search is separate and never persisted. The favorite
// repositories are one more condition, used only while the star is on.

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

// ---------------------------------------------------------------- favorites

var FAVORITE_PATTERN = /^[A-Za-z0-9-]+\/[A-Za-z0-9._-]+$/;

// In:  a stored `favoriteRepos` value (maybe hand-edited).
// Out: a new array of its valid owner/repo entries, without repeats in any letter case.
function normalizeFavorites(value) {
    var out = [];
    _list(value).forEach(function (entry) {
        var repo = entry.trim();
        if (FAVORITE_PATTERN.test(repo) && !isFavorite(repo, out))
            out.push(repo);
    });
    return out;
}

function isFavorite(repo, favorites) {
    var key = String(repo || "").toLowerCase();
    return (favorites || []).some(function (entry) { return entry.toLowerCase() === key; });
}

// In:  a stored `favoriteRepos` value and an owner/repo.
// Out: the new value to store, with that repository added or removed.
function toggleFavorite(favorites, repo) {
    var list = normalizeFavorites(favorites);
    if (!isFavorite(repo, list))
        return normalizeFavorites(list.concat([repo]));
    var key = String(repo).toLowerCase();
    return list.filter(function (entry) { return entry.toLowerCase() !== key; });
}

// Settings page and popup together: Apply stores the whole list of the page, so the
// page takes over what changed elsewhere first.
// In:  the list of the page, and the stored list before and after that change.
// Out: the page's list with the same entries added and removed; its own edits stay.
function mergeFavorites(mine, before, after) {
    var was = normalizeFavorites(before), now = normalizeFavorites(after);
    var kept = normalizeFavorites(mine).filter(function (repo) { return isFavorite(repo, now) || !isFavorite(repo, was); });
    return normalizeFavorites(kept.concat(now.filter(function (repo) { return !isFavorite(repo, was); })));
}

// What narrows the list besides the search: "favorites" (the star), "filters",
// "both" or "" for nothing.
function hiddenCause(filters, favoritesOnly) {
    if (isActive(filters))
        return favoritesOnly ? "both" : "filters";
    return favoritesOnly ? "favorites" : "";
}

// ---------------------------------------------------------------- sort

// Sort orders of the popup list (KConfig key `sortOrder`). The order applies
// inside the innermost group, or to the whole list without grouping.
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

// The items sorted by `order` alone (stable: ties keep the snapshot order), as
// new rows {item, index}.
function _sortedRows(items, order) {
    var mode = normalizeSort(order);
    return (items || []).map(function (item, index) { return { item: item, index: index }; })
        .sort(function (a, b) { return _compare(a.item, b.item, mode) || a.index - b.index; });
}

// The rows in section order, keeping their order inside each section; unknown
// sections go last, together.
function _bySection(rows) {
    var buckets = SECTIONS.map(function () { return []; }).concat([[]]);
    rows.forEach(function (row) {
        var at = SECTIONS.indexOf(row.item.section);
        buckets[at < 0 ? SECTIONS.length : at].push(row);
    });
    return Array.prototype.concat.apply([], buckets);
}

// ---------------------------------------------------------------- grouping

// Grouping dimensions (KConfig key `groupBy`): 1-3 of them in level order, or
// the token NO_GROUPING alone. An empty list never means "no grouping": KConfig
// may read it back as the default.
var DIMENSIONS = ["status", "repo", "owner", "reason", "relation", "type"];
var NO_GROUPING = "none";
var MAX_LEVELS = 3;

// Group orders. REASON_ORDER is a copy of SEVERITY in contents/code/radar/classify.py
// (tests/test_classify.py fails when they differ).
var REASON_ORDER = [
    "review_requested", "team_review", "changes_requested", "ci_failing", "conflict",
    "ready_to_merge", "new_comment", "assigned",
    "awaiting_review", "checks_running", "checking_mergeable", "awaiting_author", "open"
];
var RELATION_ORDER = ["review_requested", "team_requested", "assigned", "authored", "reviewed"];
var KIND_ORDER = ["pr", "issue"];

// In:  a stored `groupBy` value (list or comma-separated string, maybe hand-edited).
// Out: the grouping in its stored form: a new array of 1-3 distinct dimensions, or
//      ["none"]. Nothing valid gives ["status"]. Normalizing twice changes nothing.
function normalizeGroupBy(value) {
    var tokens = _list(value).map(function (token) { return token.trim(); });
    var out = [];
    for (var i = 0; i < tokens.length && out.length < MAX_LEVELS; ++i) {
        if (DIMENSIONS.indexOf(tokens[i]) >= 0 && out.indexOf(tokens[i]) < 0)
            out.push(tokens[i]);
    }
    if (out.length > 0)
        return out;
    return [tokens.indexOf(NO_GROUPING) >= 0 ? NO_GROUPING : "status"];
}

// Dimensions of a grouping in level order; empty without grouping.
function _dimensions(groupBy) {
    return normalizeGroupBy(groupBy).filter(function (dimension) { return dimension !== NO_GROUPING; });
}

// In:  a grouping (any form normalizeGroupBy accepts).
// Out: the MAX_LEVELS level choosers of the View panel, [{value, enabled, options}]:
//      value    the level's dimension, or "none";
//      enabled  false while the level before it is "none";
//      options  "none" plus the dimensions no earlier level uses.
function groupLevels(groupBy) {
    var dims = _dimensions(groupBy);
    var out = [];
    for (var level = 0; level < MAX_LEVELS; ++level) {
        var earlier = dims.slice(0, level);
        out.push({
            value: level < dims.length ? dims[level] : NO_GROUPING,
            enabled: level <= dims.length,
            options: [NO_GROUPING].concat(DIMENSIONS.filter(function (d) { return earlier.indexOf(d) < 0; }))
        });
    }
    return out;
}

// In:  a grouping, a level (0-2) and the option chosen for it in groupLevels().
// Out: the new grouping, in stored form. "none" also clears the later levels; a
//      dimension used by a later level leaves it and the rest moves up. A choice
//      that groupLevels() does not offer changes nothing.
function setGroupLevel(groupBy, level, value) {
    var dims = _dimensions(groupBy);
    var chooser = groupLevels(groupBy)[level];
    if (chooser && chooser.enabled && chooser.options.indexOf(value) >= 0) {
        var later = dims.slice(level + 1).filter(function (d) { return d !== value; });
        dims = dims.slice(0, level);
        if (value !== NO_GROUPING)
            dims = dims.concat([value], later);
    }
    return dims.length > 0 ? dims : [NO_GROUPING];
}

// In:  a grouping.
// Out: how many header steps the content of an item moves in, so that it lines up
//      with its innermost header: 0 for one level or none.
function itemIndent(groupBy) {
    return Math.max(0, _dimensions(groupBy).length - 1);
}

// In:  a grouping and a dimension.
// Out: true when a header above every item names its group in that dimension.
function groupsBy(groupBy, dimension) {
    return _dimensions(groupBy).indexOf(dimension) >= 0;
}

// In:  a grouping.
// Out: true when a repository header sits below the header of its owner.
function ownerAboveRepo(groupBy) {
    var dims = _dimensions(groupBy);
    var owner = dims.indexOf("owner");
    return owner >= 0 && owner < dims.indexOf("repo");
}

// In:  a snapshot item and a grouping.
// Out: the indexes in item.reasons that a header above the item stands for: the
//      first one under reason, "review_requested" under that relation.
function headerReasons(item, groupBy) {
    var underRequest = groupsBy(groupBy, "relation") && _groupValue(item, "relation") === "review_requested";
    var out = [];
    (item.reasons || []).forEach(function (reason, index) {
        if ((index === 0 && groupsBy(groupBy, "reason")) || (underRequest && reason.code === "review_requested"))
            out.push(index);
    });
    return out;
}

// The main value of an item in a dimension: the group it is listed under.
// "" means it has none; repositories and owners are lower-cased.
function _groupValue(item, dimension) {
    switch (dimension) {
    case "status":
        return String(item.section || "");
    case "repo":
        return String(item.repo || "").toLowerCase();
    case "owner":
        return String(item.repo || "").toLowerCase().split("/")[0];
    case "reason": {
        var first = (item.reasons || [])[0];
        return String((first && first.code) || "");
    }
    case "relation": {
        var relations = item.relations || [];
        for (var i = 0; i < RELATION_ORDER.length; ++i) {
            if (relations.indexOf(RELATION_ORDER[i]) >= 0)
                return RELATION_ORDER[i];
        }
        return "";
    }
    case "type":
        return String(item.kind || "");
    }
    return "";
}

// Compare two sibling groups. Repositories and owners: groups with a listed
// needs-me item first. Other dimensions: their fixed order, then unknown
// values. Ties are A–Z, with the empty value last.
function _compareGroups(a, b, dimension) {
    var order = { status: SECTIONS, reason: REASON_ORDER, relation: RELATION_ORDER, type: KIND_ORDER }[dimension];
    var rank = function (group) {
        if (!order)
            return group.needsMe ? 0 : 1;
        var at = order.indexOf(group.value);
        return at < 0 ? order.length : at;
    };
    if (rank(a) !== rank(b))
        return rank(a) - rank(b);
    if (a.value === "" || b.value === "")
        return a.value === b.value ? 0 : (a.value === "" ? 1 : -1);
    return a.value < b.value ? -1 : (a.value > b.value ? 1 : 0);
}

// ---------------------------------------------------------------- collapse

// Most entries kept in the KConfig key `collapsedGroups`; the oldest go first.
var MAX_COLLAPSED = 200;

// One part of a group key: every character but A-Z a-z 0-9 _ . - becomes %XXXX,
// so no value can contain a separator or the comma of a KConfig list.
function _escapePart(value) {
    return String(value).replace(/[^A-Za-z0-9_.\-]/g, function (c) {
        return "%" + ("000" + c.charCodeAt(0).toString(16)).slice(-4);
    });
}

function _keyPrefix(dims) {
    return dims.join("/") + ":";
}

// In:  a grouping and the group's values from the outermost level down to it.
// Out: its opaque key "<dimensions>:<values>", e.g. "status/repo:needs_me/acme%002fapi".
//      The key names the whole grouping, so each grouping has its own collapse state.
function groupKey(groupBy, values) {
    return _keyPrefix(_dimensions(groupBy)) + values.map(_escapePart).join("/");
}

// In:  a stored `collapsedGroups` value.
// Out: a new array of distinct keys, oldest first, at most MAX_COLLAPSED (the newest).
function normalizeCollapsed(value) {
    return _list(value).slice(-MAX_COLLAPSED);
}

// In:  a stored `collapsedGroups` value and the key of a header entry.
// Out: the new value to store, with that group collapsed or expanded.
function toggleCollapsed(collapsed, key) {
    return normalizeCollapsed(toggled(normalizeCollapsed(collapsed), key));
}

// One-time import of the legacy `collapsedSections`.
// In:  the stored `collapsedGroups` and `collapsedSections` values.
// Out: null when there is nothing to import, else the two values to store,
//      {collapsedGroups, collapsedSections: []}. Store collapsedGroups first:
//      clearing collapsedSections is what makes the import happen once.
function importCollapsedSections(collapsed, sections) {
    var legacy = _list(sections).map(function (section) { return section.trim(); });
    if (legacy.length === 0)
        return null;
    var keys = normalizeCollapsed(collapsed);
    SECTIONS.forEach(function (section) {
        var key = groupKey(["status"], [section]);
        if (legacy.indexOf(section) >= 0 && keys.indexOf(key) < 0)
            keys.push(key);
    });
    return { collapsedGroups: normalizeCollapsed(keys), collapsedSections: [] };
}

// ---------------------------------------------------------------- apply

function _newGroup(key, value) {
    return { key: key, value: value, label: value, visible: 0, total: 0, needsMe: false,
             children: [], byValue: {}, items: [] };
}

// Spelling to show per lower-cased repository and owner: the first in the snapshot.
function _spellings(items) {
    var out = { repo: {}, owner: {} };
    items.forEach(function (item) {
        var repo = String(item.repo || "");
        var owner = repo.split("/")[0];
        // "=" keeps names such as "constructor" off the object's own members.
        var repoKey = "=" + repo.toLowerCase(), ownerKey = "=" + owner.toLowerCase();
        if (out.repo[repoKey] === undefined)
            out.repo[repoKey] = repo;
        if (out.owner[ownerKey] === undefined)
            out.owner[ownerKey] = owner;
    });
    return out;
}

// Group tree of the sorted rows {item, listed}: every row counts in the total of
// each group on its path, listed rows also in `visible`; the innermost group
// holds its listed items in row order.
function _groupTree(rows, items, dims) {
    var root = _newGroup("", "");
    var spellings = _spellings(items);
    rows.forEach(function (row) {
        var group = root;
        dims.forEach(function (dimension, level) {
            var value = _groupValue(row.item, dimension);
            var child = group.byValue["=" + value];
            if (!child) {
                child = _newGroup((level === 0 ? _keyPrefix(dims) : group.key + "/") + _escapePart(value), value);
                if (spellings[dimension])
                    child.label = spellings[dimension]["=" + value];
                group.byValue["=" + value] = child;
                group.children.push(child);
            }
            child.total += 1;
            if (row.listed) {
                child.visible += 1;
                if (row.item.section === "needs_me")
                    child.needsMe = true;
            }
            group = child;
        });
        if (row.listed)
            group.items.push(row.item);
    });
    return root;
}

// Append the entries under `group` to `out`, in display order.
function _flatten(group, level, dims, collapsed, out) {
    if (level === dims.length) {
        group.items.forEach(function (item) { out.push({ type: "item", key: item.id, item: item }); });
        return;
    }
    group.children.filter(function (child) { return child.visible > 0; })
        .sort(function (a, b) { return _compareGroups(a, b, dims[level]); })
        .forEach(function (child) {
            var isCollapsed = collapsed["=" + child.key] === true;
            out.push({ type: "header", key: child.key, level: level, dimension: dims[level], value: child.label,
                       visible: child.visible, total: child.total, collapsed: isCollapsed });
            if (!isCollapsed)
                _flatten(child, level + 1, dims, collapsed, out);
        });
}

// Apply filters and search to the snapshot items, sorted by `sort` (snapshot
// order for "priority" or no sort) and grouped by `groupBy` (a stored value;
// none given means status), with the groups in `collapsed` (a stored
// `collapsedGroups` value) closed. `favorites` is the favorites list while the star
// is on; empty or absent means off. Returns:
//   visible     the items the filters, star and search let through, in section order,
//               those inside collapsed groups included;
//   hidden      how many the persisted filters and the star hide (the "N hidden" banner);
//   hiddenIds   every id not listed, by filters, star or search (`seen-all --except`);
//   total       how many items the snapshot lists;
//   sections    {needs_me: {visible, total}, changed: …, waiting: …};
//   anyChanged  listed items with changed=true (enables Mark all as seen);
//   groupBy     the grouping of the entries, in its stored form (normalizeGroupBy);
//   entries     the rows of the grouped list from top to bottom, each header before
//               its subtree, without empty groups and the content of collapsed ones:
//     {type: "header", key, level, dimension, value, visible, total, collapsed}
//         key        stable opaque key (groupKey), the argument of toggleCollapsed();
//         level      0 for the outermost;
//         value      the code of the group ("" for none), or for repo and owner the
//                    full name; Labels.headerText(entry, groupBy) is the text to show;
//         visible    listed items in this group; total counts the hidden ones too.
//     {type: "item", key, item}
//         key        the item id; item is the snapshot item.
function apply(items, filters, search, sort, groupBy, collapsed, favorites) {
    items = items || [];
    var rows = _sortedRows(items, sort);
    var f = normalize(filters);
    var starred = normalizeFavorites(favorites);
    var out = { visible: [], hidden: 0, hiddenIds: [], total: items.length, sections: {}, anyChanged: 0, entries: [] };
    for (var s = 0; s < SECTIONS.length; ++s)
        out.sections[SECTIONS[s]] = { visible: 0, total: 0 };
    _bySection(rows).forEach(function (row) {
        var item = row.item;
        var counts = out.sections[item.section];
        if (!counts)
            counts = out.sections[item.section] = { visible: 0, total: 0 };
        counts.total += 1;
        var passes = matches(item, f) && (starred.length === 0 || isFavorite(item.repo, starred));
        if (!passes)
            out.hidden += 1;
        row.listed = passes && searchMatches(item, search);
        if (row.listed) {
            out.visible.push(item);
            counts.visible += 1;
            if (item.changed)
                out.anyChanged += 1;
        } else {
            out.hiddenIds.push(item.id);
        }
    });
    out.groupBy = normalizeGroupBy(groupBy);
    var dims = _dimensions(groupBy);
    var closed = {};
    normalizeCollapsed(collapsed).forEach(function (key) { closed["=" + key] = true; });
    _flatten(_groupTree(rows, items, dims), 0, dims, closed, out.entries);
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
