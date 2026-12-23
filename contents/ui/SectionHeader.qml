import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

// Clickable section header: chevron, localized name and count ("2/5" while
// view filters hide some of the section, US-023.AC-3). Clicking (or
// Space/Enter when focused) collapses or expands the section (US-005.AC-3).
PlasmaComponents3.ItemDelegate {
    id: header

    property string sectionKey: ""
    property int count: 0
    // Items of the section before view filters; -1 when unknown.
    property int total: -1
    property bool collapsed: false

    signal toggleRequested(string sectionKey)

    readonly property string title: Labels.sectionText(sectionKey)

    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: collapsed ? i18np("%2, %1 item, collapsed", "%2, %1 items, collapsed", count, title)
                               : i18np("%2, %1 item, expanded", "%2, %1 items, expanded", count, title)

    onClicked: toggleRequested(sectionKey)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Enter || event.key === Qt.Key_Return) {
            toggleRequested(sectionKey);
            event.accepted = true;
        }
    }

    contentItem: RowLayout {
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Icon {
            Layout.preferredWidth: Kirigami.Units.iconSizes.small
            Layout.preferredHeight: Kirigami.Units.iconSizes.small
            source: header.collapsed ? (header.mirrored ? "arrow-left" : "arrow-right") : "arrow-down"
        }

        Kirigami.Heading {
            Layout.fillWidth: true
            level: 5
            text: header.title
            elide: Text.ElideRight
            color: header.sectionKey === "needs_me" ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.textColor
        }

        PlasmaComponents3.Label {
            text: Labels.sectionCountText(header.count, header.total < 0 ? header.count : header.total)
            color: Kirigami.Theme.disabledTextColor
        }
    }
}
