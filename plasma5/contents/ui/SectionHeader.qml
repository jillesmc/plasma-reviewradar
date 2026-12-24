import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

// Clickable section header: chevron, localized name and count ("2/5" while
// view filters hide some of the section, US-023.AC-3). Clicking (or
// Space/Enter when focused) collapses or expands the section (US-005.AC-3).
//
// Plasma 5.27 variant (plasma5/overlay.json): Qt 5.15 has no `as` casts or
// optional chaining, and the KF5 list item background is a
// PlasmaCore.FrameSvgItem (no KSvg); its margins are read when present.
PlasmaComponents3.ItemDelegate {
    id: header

    property string sectionKey: ""
    property int count: 0
    // Items of the section before view filters; -1 when unknown.
    property int total: -1
    property bool collapsed: false
    // The first section sits right under the search field; every later one gets
    // largeSpacing of air above it (outside its hover background), so sections
    // read as groups instead of one long run of rows.
    property bool first: false

    signal toggleRequested(string sectionKey)

    readonly property string title: Labels.sectionText(sectionKey)

    topInset: first ? 0 : Kirigami.Units.largeSpacing
    topPadding: topInset + (background && background.margins ? background.margins.top : 0)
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

        // A small chevron centered in a smallMedium-wide box: the section name
        // starts on the same column as the rows' text (their type icon is smallMedium).
        Kirigami.Icon {
            Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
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
