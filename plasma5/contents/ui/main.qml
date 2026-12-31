import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.kirigami as Kirigami

import "labels.js" as Labels
import "command.js" as Command
import "filters.js" as Filters

// Review Radar root: the Ticker and the Backend source live here; the views
// (CompactIndicator, FullView, ItemRow, SectionHeader, Footer) only render the
// snapshot printed by contents/code/radar.py (schema in the spec's _dx.md).
// Notifier (KDE popups) and SoundPlayer (canberra-gtk-play) announce the
// events of each applied snapshot.
//
// Theme rules (checked by `pw check`): colors only from Kirigami.Theme, sizes
// from Kirigami.Units, fonts inherited, icons by freedesktop name, every word
// through labels.js (i18n), times through Qt.locale().
//
// Plasma 5.27 variant (plasma5/overlay.json): the root is a plain Item whose
// tooltip, representations and expanded state live on the Plasmoid attached
// object; the context menu actions use Plasmoid.setAction() + action_<name>();
// the executable engine is PlasmaCore.DataSource; "configure" is Plasmoid.action().
// Qt 5.15 emits configHostChanged for the first evaluation of configHost while
// the item is still being created (before `connectedSources: []` is assigned,
// which would drop the poll just connected); onConfigHostChanged acts only once
// the item is complete, and the ticker's first trigger polls at startup.
Item {
    id: root

    // ------------------------------------------------------------- state

    // Last applied snapshot (memory only) and its seq (Safety invariant 4).
    property var snapshot: null
    property int lastSeq: -1
    // QML-side failure (non-zero exit, unparsable stdout, watchdog): backend_crashed.
    property var backendError: null
    // Single flight (Safety invariant 3): at most one `poll` process per instance.
    property bool polling: false
    property string pollSource: ""
    // Ticks every 30 s so relative times and freshness stay current.
    property double nowMs: Date.now()

    // Popup text search: never persisted, cleared when the popup closes (US-025.EC-1).
    property string searchText: ""
    // Set at the end of Component.onCompleted (see onConfigHostChanged).
    property bool completed: false

    signal pulseRequested()

    readonly property bool loaded: snapshot !== null
    // Real data (fresh or cached), as opposed to an error with nothing behind it:
    // without it the UI never shows zero counts (truthful UI).
    readonly property bool hasData: snapshot !== null
        && (snapshot.ok === true || (snapshot.items || []).length > 0 || !!(snapshot.error && snapshot.error.cachedAt))
    readonly property var counts: snapshot && snapshot.counts ? snapshot.counts
        : ({ needs_me: 0, changed: 0, anyChanged: 0, waiting: 0, snoozed: 0, muted: 0, out_of_scope: 0 })
    readonly property var error: backendError || (snapshot ? snapshot.error : null)
    readonly property string configHost: String(Plasmoid.configuration.ghHost || "").trim() || "github.com"
    readonly property string account: snapshot && snapshot.account ? snapshot.account : ""
    readonly property string errorLine: Labels.errorText(error, configHost)
    // Persisted view filters (ADR-003): they narrow the popup list only, never
    // the icon counts, notifications or sounds.
    readonly property var viewFilters: Filters.fromConfig({
        filterTypes: Plasmoid.configuration.filterTypes,
        filterRelations: Plasmoid.configuration.filterRelations,
        filterSections: Plasmoid.configuration.filterSections,
        filterReasons: Plasmoid.configuration.filterReasons,
        filterRepos: Plasmoid.configuration.filterRepos
    })
    // Favorite repositories and the star that lists only them (list only, like the
    // filters). Without favorites the star is off, whatever is stored.
    readonly property var favoriteRepos: Filters.normalizeFavorites(Plasmoid.configuration.favoriteRepos)
    readonly property bool favoritesOnly: Plasmoid.configuration.favoritesOnly && favoriteRepos.length > 0
    // Popup grouping, collapsed groups and sort order (persisted; list only, like the filters).
    readonly property var groupBy: Filters.normalizeGroupBy(Plasmoid.configuration.groupBy)
    readonly property var collapsedGroups: Filters.normalizeCollapsed(Plasmoid.configuration.collapsedGroups)
    readonly property string sortOrder: Filters.normalizeSort(Plasmoid.configuration.sortOrder)
    readonly property var filterView: Filters.apply(snapshot ? snapshot.items : [], viewFilters, searchText,
                                                       sortOrder, groupBy, collapsedGroups,
                                                       favoritesOnly ? favoriteRepos : [])
    // resetAt while the primary rate limit is exhausted: refresh is disabled (US-032.AC-2).
    readonly property string refreshBlockedUntil: Command.refreshBlockedUntil(snapshot, nowMs)

    readonly property string scriptPath: decodeURIComponent(
        Qt.resolvedUrl("../code/radar.py").toString().replace(/^file:\/\//, ""))
    readonly property string instanceId: String(Plasmoid.id)

    // labels.js is shared by every widget instance and settings page in the engine:
    // install this instance's i18n functions, and take them back when it is removed.
    Component.onCompleted: {
        Labels.install(i18n, i18nc, i18np, root);
        installActions();
        importCollapsedSections();
        turnStarOffWithoutFavorites();
        completed = true;
    }
    Component.onDestruction: Labels.uninstall(root)

    // A new host is a new account: drop the old view and poll at once.
    onConfigHostChanged: {
        if (!completed)
            return;
        snapshot = null;
        lastSeq = -1;
        backendError = null;
        refresh(false);
    }

    Plasmoid.onExpandedChanged: {
        if (Plasmoid.expanded)
            nowMs = Date.now();
        else
            searchText = "";
    }

    // ------------------------------------------------------------- tooltip

    Plasmoid.toolTipMainText: Plasmoid.title
    Plasmoid.toolTipSubText: {
        if (!hasData)
            return errorLine !== "" ? errorLine : i18n("Checking GitHub…");
        const lines = [Labels.tooltipCounts(counts)];
        const updated = Labels.updatedText(snapshot.fetchedAt, nowMs);
        if (updated !== "")
            lines.push(updated);
        if (errorLine !== "")
            lines.push(errorLine);
        lines.push(i18n("Middle-click to refresh"));
        return lines.join("\n");
    }

    // Context menu: Refresh and Mark all as seen (Plasma 5: setAction + action_<name>).
    function action_refresh() {
        root.refresh(true);
    }

    function action_markAllSeen() {
        root.markAllSeen();
    }

    function installActions() {
        Plasmoid.setAction("refresh", i18n("Refresh"), "view-refresh");
        Plasmoid.action("refresh").enabled = Qt.binding(() => !root.polling && root.refreshBlockedUntil === "");
        Plasmoid.setAction("markAllSeen", i18n("Mark all as seen"), "checkmark");
        Plasmoid.action("markAllSeen").enabled = Qt.binding(() => root.filterView.anyChanged > 0);
    }

    // ------------------------------------------------------------- backend

    function settings() {
        return Command.settingsObject(Plasmoid.configuration);
    }

    // Ticker entry point. Skips while a poll runs, and skips until the
    // snapshot's nextPollAt unless the user forced it. A forced refresh inside
    // an exhausted-limit window does nothing (the backend would refuse it too).
    function refresh(force) {
        if (polling)
            return;
        if (force && refreshBlockedUntil !== "")
            return;
        if (!Command.isDue(snapshot ? snapshot.nextPollAt : null, Date.now(), force))
            return;
        const cmd = Command.pollCommand(scriptPath, configHost, instanceId, settings(), force);
        polling = true;
        pollSource = cmd;
        watchdog.restart();
        executable.connectSource(cmd);
    }

    function act(verb, ids, snooze) {
        const cmd = Command.actCommand(scriptPath, configHost, instanceId, settings(), verb, ids, snooze);
        if (cmd !== "")
            executable.connectSource(cmd);
    }

    function openItem(item) {
        Qt.openUrlExternally(item.url);
        act("seen", [item.id]);
    }

    function markSeen(id) {
        act("seen", [id]);
    }

    // Shows a seen item as changed again until it is seen; no notification.
    function markUnseen(id) {
        act("unseen", [id]);
    }

    // Marks every listed item seen; items hidden by the view filters, the star or
    // the search are passed as --except and keep their state (US-009.AC-1).
    function markAllSeen() {
        if (filterView.anyChanged > 0)
            act("seen-all", filterView.hiddenIds);
    }

    function toggleFilter(group, value) {
        const key = Filters.CONFIG_KEYS[group];
        if (key)
            Plasmoid.configuration[key] = Filters.toggled(viewFilters[group], value);
    }

    // Clear resets every view filter, the search included (US-024.AC-2).
    function clearFilters() {
        for (const group of Filters.GROUPS)
            Plasmoid.configuration[Filters.CONFIG_KEYS[group]] = [];
        searchText = "";
    }

    function toggleFavorite(repo) {
        Plasmoid.configuration.favoriteRepos = Filters.toggleFavorite(favoriteRepos, repo);
    }

    // The last favorite is gone, removed here or in the settings: store the star as
    // off, so that the next favorite does not turn it on.
    function turnStarOffWithoutFavorites() {
        if (Plasmoid.configuration.favoritesOnly && favoriteRepos.length === 0)
            Plasmoid.configuration.favoritesOnly = false;
    }

    // Later: this signal can come while favoritesOnly is evaluated, and writing the
    // setting then is a binding loop.
    onFavoriteReposChanged: Qt.callLater(turnStarOffWithoutFavorites)

    function setGroupLevel(level, dimension) {
        Plasmoid.configuration.groupBy = Filters.setGroupLevel(groupBy, level, dimension);
    }

    function toggleGroup(key) {
        Plasmoid.configuration.collapsedGroups = Filters.toggleCollapsed(collapsedGroups, key);
    }

    // Sections collapsed before grouping existed stay collapsed (once: the import
    // clears collapsedSections, after the new value is stored).
    function importCollapsedSections() {
        const stored = Filters.importCollapsedSections(Plasmoid.configuration.collapsedGroups,
                                                       Plasmoid.configuration.collapsedSections);
        if (stored === null)
            return;
        Plasmoid.configuration.collapsedGroups = stored.collapsedGroups;
        Plasmoid.configuration.collapsedSections = stored.collapsedSections;
    }

    function handleResult(result, fromPoll) {
        if (result.error) {
            backendError = result.error;
            return;
        }
        const snap = result.snapshot;
        if (snap.host && snap.host !== configHost)
            return; // answer for a host the user just changed away from
        if (!Command.shouldApply(lastSeq, snap.seq))
            return;
        const prev = snapshot;
        lastSeq = snap.seq;
        backendError = null;
        nowMs = Date.now();
        snapshot = snap; // the list follows through filterView
        const before = prev && prev.counts ? prev.counts.needs_me || 0 : 0;
        const after = snap.counts ? snap.counts.needs_me || 0 : 0;
        const baseline = snap.events && snap.events.baseline;
        if (fromPoll && prev !== null && !baseline && after > before)
            pulseRequested();
        announce(snap);
    }

    // Popups and the one sound of an applied snapshot (never of one dropped by
    // seq ordering: handleResult returns before this). Delivery is at most once.
    function announce(snap) {
        const plan = Command.eventsPlan(snap);
        if (plan.summary)
            notifier.notifySummary(plan.summary);
        for (const entry of plan.popups)
            notifier.notifyItem(entry.item, entry.popup);
        if (plan.sound)
            soundPlayer.play(plan.sound);
    }

    PlasmaCore.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName); // one-shot
            const fromPoll = sourceName === root.pollSource;
            if (fromPoll) {
                root.polling = false;
                root.pollSource = "";
                watchdog.stop();
            }
            root.handleResult(Command.parseResult(data), fromPoll);
        }
    }

    // 45 s, above the backend's 25 s deadline: fires only if the poll never answers.
    Notifier {
        id: notifier
        onOpenRequested: item => root.openItem(item)
        onExpandRequested: Plasmoid.expanded = true
    }

    SoundPlayer {
        id: soundPlayer
        configuration: Plasmoid.configuration
    }

    Timer {
        id: watchdog
        interval: 45000
        repeat: false
        onTriggered: {
            if (!root.polling)
                return;
            executable.disconnectSource(root.pollSource);
            root.polling = false;
            root.pollSource = "";
            root.backendError = { code: "backend_crashed", detail: "poll did not answer within 45 s" };
        }
    }

    Timer {
        id: ticker
        interval: Math.max(60, Plasmoid.configuration.notificationsInterval) * 1000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh(false)
    }

    Timer {
        interval: 30000
        running: true
        repeat: true
        onTriggered: root.nowMs = Date.now()
    }

    // ------------------------------------------------------------- views

    Plasmoid.compactRepresentation: CompactIndicator {
        id: compact
        loaded: root.loaded
        hasData: root.hasData
        counts: root.counts
        hasError: root.error !== null && root.error !== undefined
        expanded: Plasmoid.expanded
        onToggleRequested: wasExpanded => Plasmoid.expanded = !wasExpanded
        onRefreshRequested: root.refresh(true)

        Connections {
            target: root
            function onPulseRequested() {
                compact.pulse();
            }
        }
    }

    Plasmoid.fullRepresentation: FullView {
        snapshot: root.snapshot
        loaded: root.loaded
        hasData: root.hasData
        counts: root.counts
        error: root.error
        errorLine: root.errorLine
        polling: root.polling
        refreshBlockedUntil: root.refreshBlockedUntil
        host: root.configHost
        account: root.account
        nowMs: root.nowMs
        expanded: Plasmoid.expanded
        filterView: root.filterView
        filters: root.viewFilters
        favorites: root.favoriteRepos
        favoritesOnly: root.favoritesOnly
        sortOrder: root.sortOrder
        searchText: root.searchText
        onOpenItem: item => root.openItem(item)
        onMarkSeen: id => root.markSeen(id)
        onMarkUnseen: id => root.markUnseen(id)
        onSnoozeItem: (id, kind) => root.act("snooze", [id], kind)
        onMuteItem: id => root.act("mute", [id])
        onMarkAllSeen: root.markAllSeen()
        onRefreshRequested: root.refresh(true)
        onToggleGroup: key => root.toggleGroup(key)
        onGroupLevelRequested: (level, dimension) => root.setGroupLevel(level, dimension)
        onConfigureRequested: Plasmoid.action("configure").trigger()
        onSearchEdited: text => root.searchText = text
        onToggleFilter: (group, value) => root.toggleFilter(group, value)
        onSortRequested: order => Plasmoid.configuration.sortOrder = Filters.normalizeSort(order)
        onClearFilters: root.clearFilters()
        onToggleFavorite: repo => root.toggleFavorite(repo)
        onFavoritesOnlyRequested: on => Plasmoid.configuration.favoritesOnly = on
        onCloseRequested: Plasmoid.expanded = false
    }
}
