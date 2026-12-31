import QtQuick
import QtQuick.Window

import "../../contents/ui" as UI
import "../../contents/ui/filters.js" as Filters

// Window with the real FilterMenu, wired like FullView/main.qml:
// a request writes the new value back, which re-evaluates the menu's bindings.
// Below it a real ItemRow, which records what it asks for.
// tools/plasma5.py rewrite-tests points these imports at build/plasma5.
Window {
    id: host
    width: 640
    height: 480
    visible: true

    // KLocalizedContext stand-ins: the menu calls i18n*() unqualified.
    function subst(text, args) {
        return String(text).replace(/%(\d+)/g, (m, n) => args[n - 1] === undefined ? m : String(args[n - 1]));
    }
    function i18n(text, ...args) { return subst(text, args); }
    function i18nc(context, text, ...args) { return subst(text, args); }
    function i18np(singular, plural, n, ...args) { return subst(n === 1 ? singular : plural, [n].concat(args)); }

    property alias filterMenu: filterMenu
    property alias anchorItem: anchorItem
    property alias itemRow: itemRow
    property alias itemMenu: itemMenu
    property var favoriteRequests: []
    property var rowRequests: []

    Item {
        id: anchorItem
        width: 10
        height: 10
    }

    UI.ItemRow {
        id: itemRow
        y: 300
        width: 640
        json: JSON.stringify({ id: "1", kind: "pr", repo: "acme/api", number: 1, title: "Title", state: "OPEN", changed: false,
                               reasons: [{ code: "open" }], updatedAt: "2026-12-23T10:00:00Z" })
        onOpenRequested: item => { host.rowRequests = host.rowRequests.concat(["open " + item.id]); }
        onMenuRequested: (anchor, x, y) => { host.rowRequests = host.rowRequests.concat(["menu " + x + "," + y]); }
    }

    UI.ItemMenu {
        id: itemMenu
        onFavoriteToggled: repo => {
            host.favoriteRequests = host.favoriteRequests.concat([repo]);
            itemMenu.favorites = Filters.toggleFavorite(itemMenu.favorites, repo);
        }
    }

    UI.FilterMenu {
        id: filterMenu
        items: [
            { id: "1", kind: "pr", section: "needs_me", repo: "acme/api", reasons: [{ code: "review_requested" }],
              relations: ["review_requested"] },
            { id: "2", kind: "issue", section: "waiting", repo: "acme/web", reasons: [{ code: "open" }],
              relations: ["authored"] }
        ]
        filters: Filters.normalize({})
        onToggleRequested: (group, value) => {
            const next = Object.assign({}, filterMenu.filters);
            next[group] = Filters.toggled(next[group], value);
            filterMenu.filters = next;
        }
    }
}
