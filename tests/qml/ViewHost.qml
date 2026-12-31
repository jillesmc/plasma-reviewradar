import QtQuick
import QtQuick.Layouts
import QtQuick.Window

import "../../contents/ui" as UI
import "../../contents/ui/filters.js" as Filters

// Window with the real FullView, wired like main.qml: a request writes the
// stored value, which re-evaluates Filters.apply() and the view's bindings.
// tools/plasma5.py rewrite-tests points these imports at build/plasma5.
Window {
    id: host
    width: 480
    height: 700
    visible: true

    // KLocalizedContext stand-ins: the view calls i18n*() unqualified.
    function subst(text, args) {
        return String(text).replace(/%(\d+)/g, (m, n) => args[n - 1] === undefined ? m : String(args[n - 1]));
    }
    function i18n(text, ...args) { return subst(text, args); }
    function i18nc(context, text, ...args) { return subst(text, args); }
    function i18np(singular, plural, n, ...args) { return subst(n === 1 ? singular : plural, [n].concat(args)); }

    // Stored settings, the snapshot items and the search.
    property var groupBy: ["status"]
    property var collapsedGroups: []
    property string sortOrder: "priority"
    property var items: []
    property string searchText: ""
    property var filters: ({})
    property var favorites: []
    property bool favoritesOnly: false
    property bool mirrored: false

    // What the view asked for.
    property var opened: []
    property int closeRequests: 0
    property var requests: []

    function request(name) {
        requests = requests.concat([name]);
    }

    property alias view: view
    // Here because the CI `test` job has no QtQuick.Layouts, and tst_fullview.qml must
    // load there to skip.
    readonly property real viewMinimumWidth: view.Layout.minimumWidth

    UI.FullView {
        id: view
        anchors.fill: parent
        LayoutMirroring.enabled: host.mirrored
        LayoutMirroring.childrenInherit: true
        focus: true
        loaded: true
        hasData: true
        expanded: true
        filterView: Filters.apply(host.items, host.filters, host.searchText, host.sortOrder, host.groupBy, host.collapsedGroups,
                                  host.favoritesOnly ? host.favorites : [])
        filters: Filters.normalize(host.filters)
        favorites: host.favorites
        favoritesOnly: host.favoritesOnly
        sortOrder: host.sortOrder
        searchText: host.searchText
        onSearchEdited: text => { host.searchText = text; }
        onToggleGroup: key => { host.collapsedGroups = Filters.toggleCollapsed(host.collapsedGroups, key); }
        onGroupLevelRequested: (level, dimension) => {
            host.groupBy = Filters.setGroupLevel(host.groupBy, level, dimension);
        }
        onSortRequested: order => { host.sortOrder = order; }
        onOpenItem: item => { host.opened = host.opened.concat([item.id]); }
        onCloseRequested: host.closeRequests += 1
        onRefreshRequested: host.request("refresh")
        onMarkSeen: itemId => host.request("seen " + itemId)
        onMarkAllSeen: host.request("mark all")
        onConfigureRequested: host.request("configure")
        onFavoritesOnlyRequested: on => {
            host.request("star " + on);
            host.favoritesOnly = on;
        }
        onToggleFavorite: repo => {
            host.request("favorite " + repo);
            host.favorites = Filters.toggleFavorite(host.favorites, repo);
            if (host.favorites.length === 0)
                host.favoritesOnly = false;
        }
        onClearFilters: {
            host.request("clear");
            host.filters = {};
            host.searchText = "";
        }
        onToggleFilter: (group, value) => host.request(group + " " + value)
    }
}
