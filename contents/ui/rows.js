.pragma library
// Keeps the ListModel of the popup list equal to the `entries` of Filters.apply()
// while touching only the rows that changed, so the ListView keeps its scroll
// position and current row and animates inserts and removals.
// Model roles: `key` (item id or group key), `type` ("header" or "item") and
// `json` (the snapshot item, or the header entry).

function _row(entry) {
    return { key: entry.key, type: entry.type, json: JSON.stringify(entry.type === "item" ? entry.item : entry) };
}

// Make `model` equal to `entries`, matching rows by key.
function sync(model, entries) {
    var wanted = {};
    entries.forEach(function (entry) { wanted["=" + entry.key] = true; });
    for (var i = model.count - 1; i >= 0; --i) {
        if (!wanted["=" + model.get(i).key])
            model.remove(i);
    }
    entries.forEach(function (entry, at) {
        var row = _row(entry);
        var found = at;
        while (found < model.count && model.get(found).key !== row.key)
            ++found;
        if (found >= model.count) {
            model.insert(at, row);
            return;
        }
        if (found !== at)
            model.move(found, at, 1);
        if (model.get(at).json !== row.json)
            model.set(at, row);
    });
}

// The item to select once `model` shows `entries`, when row `at` is selected now:
// the same item, else the nearest one after it that stays, else before it.
// Returns its index in `entries`, or -1.
function selectionAfter(model, at, entries) {
    if (at < 0 || at >= model.count)
        return -1;
    var items = {};
    entries.forEach(function (entry, index) {
        if (entry.type === "item")
            items["=" + entry.key] = index;
    });
    function find(from, step) {
        for (var i = from; i >= 0 && i < model.count; i += step) {
            var index = items["=" + model.get(i).key];
            if (index !== undefined)
                return index;
        }
        return -1;
    }
    var next = find(at, 1);
    return next >= 0 ? next : find(at - 1, -1);
}

// Replace every row. For a new grouping: detach the view first, so nothing animates.
function reset(model, entries) {
    model.clear();
    entries.forEach(function (entry) { model.append(_row(entry)); });
}
