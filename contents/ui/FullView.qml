import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import org.kde.plasma.plasmoid
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.extras as PlasmaExtras
import org.kde.kirigami as Kirigami
import org.kde.kquickcontrolsaddons as KQuickControlsAddons

import "labels.js" as Labels

// Popup: header (title, refresh, mark all seen, settings), banners (error,
// offline, rate limit), the sectioned list (Needs me → Changed → Waiting on
// others) or a placeholder, and the footer.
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

    signal openItem(var item)
    signal markSeen(string itemId)
    signal markAllSeen()
    signal refreshRequested()
    signal toggleSection(string section)
    signal configureRequested()
    signal closeRequested()

    readonly property bool canMarkAll: hasData && counts && counts.anyChanged > 0
    readonly property bool canRefresh: refreshBlockedUntil === ""
    // Screen.height is 0 until the popup window exists; never collapse to 0 then.
    readonly property real maxHeight: Screen.height > 0 ? Screen.height * 0.75 : Kirigami.Units.gridUnit * 40
    readonly property real chromeHeight: (header ? header.implicitHeight : 0) + (footer && footer.visible ? footer.implicitHeight : 0)
        + (banner.visible ? banner.implicitHeight + Kirigami.Units.smallSpacing * 2 : 0)
    // "", "loading", "all_clear", "gh_missing", "signed_out" or "error".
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
        return "all_clear";
    }
    // Error, offline and rate-limit banner over cached data (_uiux S3). The
    // no-data error states are full placeholders instead, never both.
    readonly property var bannerInfo: placeholderState === "" || placeholderState === "all_clear"
        ? Labels.errorBanner(error, host) : null

    readonly property real placeholderHeight: {
        switch (placeholderState) {
        case "loading": return loadingBox.implicitHeight;
        case "all_clear": return allClearMessage.implicitHeight;
        case "gh_missing": return ghMissingMessage.implicitHeight;
        case "signed_out": return signedOutMessage.implicitHeight;
        case "error": return errorMessage.implicitHeight;
        }
        return 0;
    }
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
            list.forceActiveFocus();
        }
    }

    Keys.onPressed: event => {
        const ctrl = event.modifiers & Qt.ControlModifier;
        const shift = event.modifiers & Qt.ShiftModifier;
        if (ctrl && event.key === Qt.Key_R) {
            view.refreshRequested();
        } else if (ctrl && shift && event.key === Qt.Key_A) {
            view.markAllSeen();
        } else if (event.key === Qt.Key_Escape) {
            view.closeRequested();
        } else {
            return;
        }
        event.accepted = true;
    }

    KQuickControlsAddons.Clipboard {
        id: clipboard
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
                    onClicked: view.markAllSeen()
                }

                HoverHandler {
                    id: markAllHover
                }
                PlasmaComponents3.ToolTip.text: view.canMarkAll ? markAllButton.text : i18n("Nothing to mark")
                PlasmaComponents3.ToolTip.visible: markAllHover.hovered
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
        }
    }

    Kirigami.InlineMessage {
        id: banner
        anchors {
            top: parent.top
            left: parent.left
            right: parent.right
            margins: Kirigami.Units.smallSpacing
        }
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

    Item {
        anchors {
            top: banner.visible ? banner.bottom : parent.top
            topMargin: banner.visible ? Kirigami.Units.smallSpacing : 0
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
                    count: view.counts && view.counts[section] ? view.counts[section] : 0
                    collapsed: view.isCollapsed(section)
                    onToggleRequested: key => view.toggleSection(key)
                }

                delegate: ItemRow {
                    collapsed: view.isCollapsed(section)
                    nowMs: view.nowMs
                    onOpenRequested: item => view.openItem(item)
                    onMarkSeenRequested: itemId => view.markSeen(itemId)
                }

                add: Transition {
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Kirigami.Units.longDuration }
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
                        }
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
                    }
                }
            }
        }

        // First load: busy, never zero counts (US-004.EC-1).
        ColumnLayout {
            id: loadingBox
            anchors.centerIn: parent
            width: parent.width - Kirigami.Units.gridUnit * 2
            visible: view.placeholderState === "loading"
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
            width: parent.width - Kirigami.Units.gridUnit * 4
            visible: view.placeholderState === "all_clear"
            iconName: "checkmark"
            text: i18n("All clear")
            explanation: i18n("Nothing needs you right now")
        }

        PlasmaExtras.PlaceholderMessage {
            id: ghMissingMessage
            anchors.centerIn: parent
            width: parent.width - Kirigami.Units.gridUnit * 4
            visible: view.placeholderState === "gh_missing"
            iconName: "dialog-error"
            text: i18n("GitHub CLI not found")
            explanation: i18n("Install the gh package")
        }

        PlasmaExtras.PlaceholderMessage {
            id: signedOutMessage
            anchors.centerIn: parent
            width: parent.width - Kirigami.Units.gridUnit * 4
            visible: view.placeholderState === "signed_out"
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
            width: parent.width - Kirigami.Units.gridUnit * 4
            visible: view.placeholderState === "error"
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
    }
}
