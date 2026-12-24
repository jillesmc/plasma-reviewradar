import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import org.kde.plasma.plasmoid
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.extras as PlasmaExtras
import org.kde.kirigami as Kirigami
import org.kde.kquickcontrolsaddons as KQuickControlsAddons

import "labels.js" as Labels
import "filters.js" as Filters

// Popup: header (title, refresh, mark all seen, filters, settings), banners
// (error, offline, rate limit, hidden by filters, mark-all confirmation), the
// search field, the sectioned list (Needs me → Changed → Waiting on others) or
// a placeholder, and the footer.
// 30 grid units wide; grows with content up to 75 % of the screen height,
// then the list scrolls vertically (never horizontally). Header and footer
// stay pinned outside the scroll area.
PlasmaExtras.Representation {
    id: view

    property ListModel model
    property var snapshot: null
    property bool loaded: false
    // A snapshot that carries real data (fresh or cached), not just an error.
    property bool hasData: false
    property var counts: ({})
    property var error: null
    property string errorLine: ""
    property bool polling: false
    // resetAt of an exhausted-limit window: refresh disabled until then (US-032.AC-2).
    property string refreshBlockedUntil: ""
    property string host: ""
    property string account: ""
    property double nowMs: Date.now()
    property bool expanded: false
    property var collapsedSections: []
    // Filters.apply() result over the snapshot items, the persisted filter set
    // and the search text (owned by main.qml).
    property var filterView: Filters.apply([], {}, "")
    property var filters: Filters.normalize({})
    property string sortOrder: "priority"
    property string searchText: ""

    signal openItem(var item)
    signal markSeen(string itemId)
    signal markUnseen(string itemId)
    signal snoozeItem(string itemId, string kind)
    signal muteItem(string itemId)
    signal markAllSeen()
    signal refreshRequested()
    signal toggleSection(string section)
    signal configureRequested()
    signal closeRequested()
    signal searchEdited(string text)
    signal toggleFilter(string group, string value)
    signal sortRequested(string order)
    signal clearFilters()

    // Only listed items are marked: hidden ones go to --except (US-009.AC-1).
    readonly property bool canMarkAll: hasData && filterView.anyChanged > 0
    readonly property bool filtersActive: Filters.isActive(filters)
    readonly property bool canRefresh: refreshBlockedUntil === ""
    // Screen.height is 0 until the popup window exists; never collapse to 0 then.
    readonly property real maxHeight: Screen.height > 0 ? Screen.height * 0.75 : Kirigami.Units.gridUnit * 40
    readonly property real chromeHeight: (header ? header.implicitHeight : 0) + (footer && footer.visible ? footer.implicitHeight : 0)
        + (topArea.visible ? topAreaHeight + Kirigami.Units.smallSpacing * 2 : 0)
    // Mirror of topArea.implicitHeight, set from its change signal (in topArea)
    // instead of read in the chromeHeight binding: on Qt 5.15 that getter re-runs
    // the layout and can emit implicitHeightChanged while chromeHeight is being
    // evaluated (an InlineMessage row changes height once the layout gives it a
    // width), which Qt reports as a binding loop on chromeHeight. The value and
    // the moments it changes are the same as reading it directly.
    property real topAreaHeight: 0
    // "", "loading", "all_clear", "no_matches", "gh_missing", "signed_out" or "error".
    readonly property string placeholderState: {
        if (model && model.count > 0)
            return "";
        const code = error ? error.code : "";
        if (code === "gh_missing")
            return "gh_missing";
        if (code === "gh_unauthenticated")
            return "signed_out";
        if (!loaded)
            return error ? "error" : "loading";
        if (error && !error.cachedAt)
            return "error";
        // The snapshot lists items, but the view filters or the search hide them all.
        if (filterView.total > 0)
            return "no_matches";
        return "all_clear";
    }
    // Error, offline and rate-limit banner over cached data (_uiux S3). The
    // no-data error states are full placeholders instead, never both.
    readonly property var bannerInfo: placeholderState === "" || placeholderState === "all_clear"
        || placeholderState === "no_matches" ? Labels.errorBanner(error, host) : null
    // The search field shows whenever there is something to search.
    readonly property bool searchVisible: hasData && filterView.total > 0
    readonly property bool hiddenBannerVisible: hasData && filterView.hidden > 0
    // Section of the first listed row (the model mirrors filterView.visible): its
    // header gets no extra space above it.
    readonly property string firstSection: filterView.visible.length > 0 ? filterView.visible[0].section : ""
    // The mark-all confirmation is shown for 3 s after Mark all as seen.
    property bool markedVisible: false

    // Implicit height of the shown placeholder. Set from change handlers rather
    // than bound, for the reason given at topAreaHeight: the placeholders are
    // layouts with wrapping text, and reading their implicitHeight in a binding
    // is a binding loop on Qt 5.15 (seen in the no-data error state).
    property real placeholderHeight: 0

    function updatePlaceholderHeight() {
        const shown = {
            "loading": loadingBox,
            "all_clear": allClearMessage,
            "no_matches": noMatchesMessage,
            "gh_missing": ghMissingMessage,
            "signed_out": signedOutMessage,
            "error": errorMessage
        }[placeholderState];
        placeholderHeight = shown ? shown.implicitHeight : 0;
    }

    onPlaceholderStateChanged: updatePlaceholderHeight()
    Component.onCompleted: updatePlaceholderHeight()
    readonly property real bodyHeight: placeholderState === ""
        ? list.contentHeight + Kirigami.Units.smallSpacing * 2
        : placeholderHeight + Kirigami.Units.gridUnit * 2

    function isCollapsed(section) {
        return collapsedSections.indexOf(section) >= 0;
    }

    // Next visible (not collapsed) row from `from` in direction `step`, or -1.
    function nextRow(from, step) {
        for (let i = from + step; i >= 0 && i < model.count; i += step) {
            if (!isCollapsed(model.get(i).section))
                return i;
        }
        return -1;
    }

    function currentItem() {
        if (list.currentIndex < 0 || list.currentIndex >= model.count)
            return null;
        return JSON.parse(model.get(list.currentIndex).json);
    }

    function requestMarkAll() {
        if (!canMarkAll)
            return;
        markedMessage.text = Labels.markedAllText(filterView.visible.length, filterView.hiddenIds.length);
        markedVisible = true;
        markedTimer.restart();
        view.markAllSeen();
    }

    function focusSearch(text) {
        if (!searchVisible)
            return false;
        searchField.forceActiveFocus();
        if (text)
            searchField.insert(searchField.cursorPosition, text);
        return true;
    }

    onSearchTextChanged: {
        if (searchField.text !== searchText)
            searchField.text = searchText;
    }

    Layout.preferredWidth: Kirigami.Units.gridUnit * 30
    Layout.minimumWidth: Kirigami.Units.gridUnit * 20
    // A placeholder must fit whole (its action button included); a list may scroll.
    Layout.minimumHeight: Math.min(maxHeight, chromeHeight
        + (placeholderState === "" ? Kirigami.Units.gridUnit * 10 : bodyHeight))
    Layout.maximumHeight: maxHeight
    Layout.preferredHeight: Math.min(maxHeight, chromeHeight + bodyHeight)
    collapseMarginsHint: true

    onExpandedChanged: {
        if (expanded) {
            list.currentIndex = -1;
            list.positionViewAtBeginning();
            // The search field comes first, then the rows (_uiux keyboard rules).
            if (!focusSearch(""))
                list.forceActiveFocus();
        } else {
            markedVisible = false;
        }
    }

    Keys.onPressed: event => {
        const ctrl = event.modifiers & Qt.ControlModifier;
        const shift = event.modifiers & Qt.ShiftModifier;
        if (ctrl && event.key === Qt.Key_R) {
            view.refreshRequested();
        } else if (ctrl && shift && event.key === Qt.Key_A) {
            view.requestMarkAll();
        } else if (event.key === Qt.Key_Escape) {
            // Esc clears the search first, then closes the popup.
            if (view.searchText !== "")
                view.searchEdited("");
            else
                view.closeRequested();
        } else {
            return;
        }
        event.accepted = true;
    }

    KQuickControlsAddons.Clipboard {
        id: clipboard
    }

    // Copy link / Copy checkout command: clipboard plus a transient confirmation (US-028, US-029).
    function copyText(text, kind) {
        clipboard.content = text;
        copiedMessage.text = Labels.copiedText(kind);
        copiedMessage.visible = true;
        copiedTimer.restart();
    }

    ItemMenu {
        id: itemMenu
        host: view.host
        onOpenRequested: item => view.openItem(item)
        onMarkSeenRequested: itemId => view.markSeen(itemId)
        onMarkUnseenRequested: itemId => view.markUnseen(itemId)
        onSnoozeRequested: (itemId, kind) => view.snoozeItem(itemId, kind)
        onMuteRequested: itemId => view.muteItem(itemId)
        onCopyRequested: (text, kind) => view.copyText(text, kind)
    }

    Timer {
        id: copiedTimer
        interval: 2500
        onTriggered: copiedMessage.visible = false
    }

    header: PlasmaExtras.PlasmoidHeading {
        RowLayout {
            anchors.fill: parent
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Heading {
                Layout.fillWidth: true
                level: 3
                text: i18n("Review Radar")
                elide: Text.ElideRight
            }

            Item {
                Layout.preferredWidth: refreshButton.implicitWidth
                Layout.preferredHeight: refreshButton.implicitHeight

                PlasmaComponents3.ToolButton {
                    id: refreshButton
                    anchors.fill: parent
                    visible: !view.polling
                    enabled: view.canRefresh
                    icon.name: "view-refresh"
                    display: PlasmaComponents3.AbstractButton.IconOnly
                    text: i18n("Refresh (Ctrl+R)")
                    Accessible.name: i18n("Refresh")
                    Accessible.description: view.canRefresh ? "" : Labels.refreshBlockedText(view.refreshBlockedUntil)
                    onClicked: view.refreshRequested()
                }

                // A disabled button gets no hover: the wrapper keeps the tooltip
                // ("Rate limit — resumes at 18:40").
                HoverHandler {
                    id: refreshHover
                }
                PlasmaComponents3.ToolTip.text: view.canRefresh ? refreshButton.text
                    : Labels.refreshBlockedText(view.refreshBlockedUntil)
                PlasmaComponents3.ToolTip.visible: refreshHover.hovered && !view.polling

                PlasmaComponents3.BusyIndicator {
                    anchors.centerIn: parent
                    width: Kirigami.Units.iconSizes.smallMedium
                    height: width
                    visible: view.polling
                    running: visible
                    Accessible.name: i18n("Refreshing")
                }
            }

            // Wrapper: a disabled button gets no hover, but its tooltip must
            // still explain why ("Nothing to mark", US-009.EC-1).
            Item {
                Layout.preferredWidth: markAllButton.implicitWidth
                Layout.preferredHeight: markAllButton.implicitHeight

                PlasmaComponents3.ToolButton {
                    id: markAllButton
                    anchors.fill: parent
                    enabled: view.canMarkAll
                    icon.name: "checkmark"
                    display: PlasmaComponents3.AbstractButton.IconOnly
                    text: i18n("Mark all as seen (Ctrl+Shift+A)")
                    Accessible.name: i18n("Mark all as seen")
                    onClicked: view.requestMarkAll()
                }

                HoverHandler {
                    id: markAllHover
                }
                PlasmaComponents3.ToolTip.text: view.canMarkAll ? markAllButton.text : i18n("Nothing to mark")
                PlasmaComponents3.ToolTip.visible: markAllHover.hovered
            }

            // Sort inside each section (the sections themselves stay fixed).
            PlasmaComponents3.ToolButton {
                id: sortButton
                icon.name: "view-sort"
                display: PlasmaComponents3.AbstractButton.IconOnly
                text: i18n("Sort")
                checked: sortMenu.visible
                Accessible.name: text
                Accessible.description: Labels.sortButtonText(view.sortOrder)
                onClicked: sortMenu.popup(sortButton, 0, sortButton.height)
                PlasmaComponents3.ToolTip.text: Labels.sortButtonText(view.sortOrder)
                PlasmaComponents3.ToolTip.visible: hovered && !sortMenu.visible

                SortMenu {
                    id: sortMenu
                    current: view.sortOrder
                    onSortRequested: order => view.sortRequested(order)
                }
            }

            PlasmaComponents3.ToolButton {
                id: filterButton
                icon.name: "view-filter"
                display: PlasmaComponents3.AbstractButton.IconOnly
                text: i18n("Filters")
                checked: filterMenu.visible
                Accessible.name: text
                Accessible.description: view.filtersActive ? i18n("Filters active") : ""
                onClicked: filterMenu.popup(filterButton, 0, filterButton.height)
                PlasmaComponents3.ToolTip.text: view.filtersActive ? i18n("Filters (active)") : text
                PlasmaComponents3.ToolTip.visible: hovered && !filterMenu.visible

                // Active-state dot, also when the filters hide nothing (US-024.EC-1).
                Rectangle {
                    anchors {
                        top: parent.top
                        right: parent.right
                        margins: Kirigami.Units.smallSpacing
                    }
                    width: Kirigami.Units.smallSpacing * 2
                    height: width
                    radius: width / 2
                    color: Kirigami.Theme.highlightColor
                    visible: view.filtersActive
                }

                FilterMenu {
                    id: filterMenu
                    items: view.snapshot && view.snapshot.items ? view.snapshot.items : []
                    filters: view.filters
                    onToggleRequested: (group, value) => view.toggleFilter(group, value)
                    onClearRequested: view.clearFilters()
                    onScopeSettingsRequested: view.configureRequested()
                }
            }

            PlasmaComponents3.ToolButton {
                icon.name: "configure"
                display: PlasmaComponents3.AbstractButton.IconOnly
                text: i18n("Settings")
                Accessible.name: text
                onClicked: view.configureRequested()
                PlasmaComponents3.ToolTip.text: text
                PlasmaComponents3.ToolTip.visible: hovered
            }
        }
    }

    footer: PlasmaExtras.PlasmoidHeading {
        position: PlasmaComponents3.ToolBar.Footer
        visible: view.hasData

        Footer {
            anchors.fill: parent
            snapshot: view.snapshot
            account: view.account
            host: view.host
            nowMs: view.nowMs
            // "out_of_scope" and "muted": Plasma's applet config dialog always opens on
            // its first page and offers applets no way to pick another one, so these
            // open the settings dialog; the Scope and Muted pages are in its sidebar.
            // The "snoozed" count opens its own list inside Footer.
            onSilencedClicked: key => view.configureRequested()
        }
    }

    // Banners pinned under the header (outside the scroll area), then the search field.
    ColumnLayout {
        id: topArea
        anchors {
            top: parent.top
            left: parent.left
            right: parent.right
            margins: Kirigami.Units.smallSpacing
        }
        spacing: Kirigami.Units.smallSpacing
        visible: view.bannerInfo !== null || view.hiddenBannerVisible || view.markedVisible || view.searchVisible
        onImplicitHeightChanged: view.topAreaHeight = implicitHeight

        Kirigami.InlineMessage {
            id: banner
            Layout.fillWidth: true
            visible: view.bannerInfo !== null
            type: view.bannerInfo && view.bannerInfo.type === "warning" ? Kirigami.MessageType.Warning : Kirigami.MessageType.Error
            text: view.bannerInfo ? view.bannerInfo.text : ""
            actions: [
                Kirigami.Action {
                    icon.name: "view-refresh"
                    text: i18n("Retry")
                    visible: !!view.bannerInfo && view.bannerInfo.action === "retry"
                    enabled: !view.polling && view.canRefresh
                    onTriggered: view.refreshRequested()
                },
                Kirigami.Action {
                    icon.name: "edit-copy"
                    text: i18n("Copy %1", Labels.loginCommand(view.host))
                    visible: !!view.bannerInfo && view.bannerInfo.action === "copy_login"
                    onTriggered: clipboard.content = Labels.loginCommand(view.host)
                }
            ]
        }

        // "7 hidden by filters · Clear" while the persisted filters hide items (US-024.AC-2).
        Kirigami.InlineMessage {
            id: hiddenBanner
            Layout.fillWidth: true
            visible: view.hiddenBannerVisible
            type: Kirigami.MessageType.Information
            text: Labels.hiddenText(view.filterView.hidden)
            actions: [
                Kirigami.Action {
                    icon.name: "edit-clear-all"
                    text: i18n("Clear")
                    onTriggered: view.clearFilters()
                }
            ]
        }

        // Mark-all confirmation: "Marked 6 seen · 3 hidden by filters not affected" (US-009.AC-1).
        Kirigami.InlineMessage {
            id: markedMessage
            Layout.fillWidth: true
            visible: view.markedVisible
            type: Kirigami.MessageType.Positive

            Timer {
                id: markedTimer
                interval: 3000
                onTriggered: view.markedVisible = false
            }
        }

        PlasmaExtras.SearchField {
            id: searchField
            Layout.fillWidth: true
            visible: view.searchVisible
            placeholderText: i18n("Search items")
            Accessible.name: i18n("Search items")
            onTextChanged: {
                if (text !== view.searchText)
                    view.searchEdited(text);
            }
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Down && view.model.count > 0) {
                    const next = view.nextRow(-1, 1);
                    list.forceActiveFocus();
                    if (next >= 0) {
                        list.currentIndex = next;
                        list.positionViewAtIndex(next, ListView.Contain);
                    }
                    event.accepted = true;
                } else if (event.key === Qt.Key_Escape) {
                    if (text !== "")
                        view.searchEdited("");
                    else
                        view.closeRequested();
                    event.accepted = true;
                }
            }
        }
    }

    Item {
        anchors {
            top: topArea.visible ? topArea.bottom : parent.top
            topMargin: topArea.visible ? Kirigami.Units.smallSpacing : 0
            left: parent.left
            right: parent.right
            bottom: parent.bottom
        }
        clip: true

        PlasmaComponents3.ScrollView {
            id: scroll
            anchors.fill: parent
            visible: view.placeholderState === ""
            contentWidth: availableWidth
            PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff

            ListView {
                id: list
                model: view.model
                clip: true
                focus: true
                activeFocusOnTab: true
                currentIndex: -1
                keyNavigationEnabled: false
                boundsBehavior: Flickable.StopAtBounds
                topMargin: Kirigami.Units.smallSpacing
                bottomMargin: Kirigami.Units.smallSpacing
                Accessible.role: Accessible.List
                Accessible.name: i18n("Tracked items")

                section.property: "section"
                section.criteria: ViewSection.FullString
                section.delegate: SectionHeader {
                    required property string section
                    width: ListView.view ? ListView.view.width : implicitWidth
                    sectionKey: section
                    first: section === view.firstSection
                    count: view.filterView.sections[section] ? view.filterView.sections[section].visible : 0
                    total: view.filterView.sections[section] ? view.filterView.sections[section].total : 0
                    collapsed: view.isCollapsed(section)
                    onToggleRequested: key => view.toggleSection(key)
                }

                delegate: ItemRow {
                    id: itemRow
                    collapsed: view.isCollapsed(section)
                    nowMs: view.nowMs
                    onOpenRequested: item => view.openItem(item)
                    onMarkSeenRequested: itemId => view.markSeen(itemId)
                    onMenuRequested: (anchor, x, y) => itemMenu.popupFor(itemRow.item, itemRow.canMarkSeen, anchor, x, y)
                }

                // Row insert/remove (_uiux.md Motion), all over longDuration: an inserted row
                // fades in while sliding down a little; a removed row fades out while the rows
                // below slide up (displaced). Kirigami units drop to ~0 when animations are instant.
                add: Transition {
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Kirigami.Units.longDuration }
                    NumberAnimation {
                        property: "y"
                        from: ViewTransition.destination.y - Kirigami.Units.gridUnit
                        duration: Kirigami.Units.longDuration
                        easing.type: Easing.OutQuad
                    }
                }
                remove: Transition {
                    NumberAnimation { property: "opacity"; to: 0; duration: Kirigami.Units.longDuration }
                }
                displaced: Transition {
                    NumberAnimation { property: "y"; duration: Kirigami.Units.longDuration; easing.type: Easing.OutQuad }
                    NumberAnimation { property: "opacity"; to: 1; duration: Kirigami.Units.longDuration }
                }

                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
                        const step = event.key === Qt.Key_Down ? 1 : -1;
                        const start = currentIndex < 0 ? (step > 0 ? -1 : view.model.count) : currentIndex;
                        const next = view.nextRow(start, step);
                        if (next >= 0) {
                            currentIndex = next;
                            positionViewAtIndex(next, ListView.Contain);
                        } else if (step < 0 && view.focusSearch("")) {
                            currentIndex = -1; // Up from the first row returns to the search field
                        }
                        event.accepted = true;
                        return;
                    }
                    // Typing moves focus to the search field (US-025.AC-2); Space stays "mark seen".
                    const printable = event.text !== "" && event.text !== " " && event.text.charCodeAt(0) >= 32
                        && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier));
                    if (printable && view.focusSearch(event.text)) {
                        event.accepted = true;
                        return;
                    }
                    const item = view.currentItem();
                    if (!item)
                        return;
                    if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                        view.openItem(item);
                        event.accepted = true;
                    } else if (event.key === Qt.Key_Space && !(event.modifiers & Qt.ControlModifier)) {
                        view.markSeen(item.id);
                        event.accepted = true;
                    } else if (event.key === Qt.Key_Menu
                               || (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier))) {
                        const current = currentItem as ItemRow;
                        if (current)
                            itemMenu.popupFor(current.item, current.canMarkSeen, current, NaN, NaN);
                        event.accepted = true;
                    }
                }
            }
        }

        // First load: busy, never zero counts (US-004.EC-1).
        ColumnLayout {
            id: loadingBox
            anchors.centerIn: parent
            // Never 0 or less (here and in the placeholders below): while the popup is still
            // 0 wide, Qt 5.15 layouts with wrapping text warn "Detected recursive rearrange".
            width: Math.max(Kirigami.Units.gridUnit, parent.width - Kirigami.Units.gridUnit * 2)
            visible: view.placeholderState === "loading"
            onImplicitHeightChanged: view.updatePlaceholderHeight()
            spacing: Kirigami.Units.largeSpacing

            PlasmaComponents3.BusyIndicator {
                Layout.alignment: Qt.AlignHCenter
                running: parent.visible
            }
            PlasmaComponents3.Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: i18n("Checking GitHub…")
                wrapMode: Text.Wrap
            }
        }

        PlasmaExtras.PlaceholderMessage {
            id: allClearMessage
            anchors.centerIn: parent
            width: Math.max(Kirigami.Units.gridUnit, parent.width - Kirigami.Units.gridUnit * 4)
            visible: view.placeholderState === "all_clear"
            onImplicitHeightChanged: view.updatePlaceholderHeight()
            iconName: "checkmark"
            text: i18n("All clear")
            explanation: i18n("Nothing needs you right now")
        }

        PlasmaExtras.PlaceholderMessage {
            id: noMatchesMessage
            anchors.centerIn: parent
            width: Math.max(Kirigami.Units.gridUnit, parent.width - Kirigami.Units.gridUnit * 4)
            visible: view.placeholderState === "no_matches"
            onImplicitHeightChanged: view.updatePlaceholderHeight()
            iconName: "view-filter"
            text: i18n("No items match your filters")
            helpfulAction: Kirigami.Action {
                icon.name: "edit-clear-all"
                text: i18n("Clear filters")
                onTriggered: view.clearFilters()
            }
        }

        PlasmaExtras.PlaceholderMessage {
            id: ghMissingMessage
            anchors.centerIn: parent
            width: Math.max(Kirigami.Units.gridUnit, parent.width - Kirigami.Units.gridUnit * 4)
            visible: view.placeholderState === "gh_missing"
            onImplicitHeightChanged: view.updatePlaceholderHeight()
            iconName: "dialog-error"
            text: i18n("GitHub CLI not found")
            explanation: i18n("Install the gh package")
        }

        PlasmaExtras.PlaceholderMessage {
            id: signedOutMessage
            anchors.centerIn: parent
            width: Math.max(Kirigami.Units.gridUnit, parent.width - Kirigami.Units.gridUnit * 4)
            visible: view.placeholderState === "signed_out"
            onImplicitHeightChanged: view.updatePlaceholderHeight()
            iconName: "dialog-password"
            text: i18n("Not signed in to GitHub")
            explanation: Labels.loginCommand(view.host)
            helpfulAction: Kirigami.Action {
                icon.name: "edit-copy"
                text: i18n("Copy command")
                onTriggered: clipboard.content = Labels.loginCommand(view.host)
            }
        }

        PlasmaExtras.PlaceholderMessage {
            id: errorMessage
            anchors.centerIn: parent
            width: Math.max(Kirigami.Units.gridUnit, parent.width - Kirigami.Units.gridUnit * 4)
            visible: view.placeholderState === "error"
            onImplicitHeightChanged: view.updatePlaceholderHeight()
            iconName: "dialog-warning"
            text: view.error && view.error.code === "backend_crashed" ? view.errorLine : i18n("Could not reach GitHub")
            explanation: view.error && view.error.code === "backend_crashed"
                ? (view.error.detail || "") : view.errorLine
            helpfulAction: Kirigami.Action {
                icon.name: "view-refresh"
                text: i18n("Retry")
                enabled: !view.polling && view.canRefresh
                onTriggered: view.refreshRequested()
            }
        }

        // "Link copied" / "Checkout command copied", over the bottom of the list for 2.5 s.
        Kirigami.InlineMessage {
            id: copiedMessage
            anchors {
                left: parent.left
                right: parent.right
                bottom: parent.bottom
                margins: Kirigami.Units.smallSpacing
            }
            visible: false
            type: Kirigami.MessageType.Positive
            showCloseButton: true
        }
    }
}
