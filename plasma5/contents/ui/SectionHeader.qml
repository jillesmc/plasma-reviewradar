import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

// Clickable group header: chevron, group name and count ("2/5" while view filters
// or the search hide some of the group, US-023.AC-3). Deeper levels are slightly
// indented and lighter; "Needs me" is red at every level. A repository below its
// owner shows its short name; screen readers get the full one. Clicking (or
// Space/Enter when focused) collapses or expands the group.
//
// Plasma 5.27 variant (plasma5/overlay.json): Qt 5.15 has no `as` casts or
// optional chaining, and the KF5 list item background is a
// PlasmaCore.FrameSvgItem (no KSvg); its margins are read when present.
PlasmaComponents3.ItemDelegate {
    id: header

    // Header entry of Filters.apply().
    required property var entry
    // Grouping of the list, comma-separated.
    property string groupBy: "none"
    // The first header sits right under the search field; every later outermost one
    // gets largeSpacing of air above it (outside its hover background), so groups
    // read as groups instead of one long run of rows. Nested ones get smallSpacing.
    property bool first: false

    signal toggleRequested(string key)

    readonly property string title: Labels.headerText(entry, groupBy)
    readonly property bool needsMe: entry.dimension === "status" && entry.value === "needs_me"
    readonly property real strength: needsMe ? 1 : 1 - entry.level * 0.15

    topInset: first ? 0 : entry.level === 0 ? Kirigami.Units.largeSpacing : Kirigami.Units.smallSpacing
    topPadding: topInset + (background && background.margins ? background.margins.top : 0)
    // Not in the default Tab chain, which follows the creation order of the
    // delegates and skips those out of view: FullView moves the focus by row.
    activeFocusOnTab: false
    Accessible.role: Accessible.Button
    Accessible.name: Labels.groupHeaderText(Labels.groupText(entry.dimension, entry.value),
                                            entry.visible, entry.level, entry.collapsed)

    onClicked: toggleRequested(entry.key)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Enter || event.key === Qt.Key_Return) {
            toggleRequested(entry.key);
            event.accepted = true;
        }
    }

    contentItem: RowLayout {
        spacing: Kirigami.Units.smallSpacing

        // A small chevron centered in a smallMedium-wide box: the innermost name starts
        // on the same column as the rows' text (their type icon is smallMedium, and
        // ItemRow moves in by the same step per level).
        Kirigami.Icon {
            Layout.leftMargin: header.entry.level * Kirigami.Units.largeSpacing
            Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
            Layout.preferredHeight: Kirigami.Units.iconSizes.small
            opacity: header.strength
            source: header.entry.collapsed ? (header.mirrored ? "arrow-left" : "arrow-right") : "arrow-down"
        }

        Kirigami.Heading {
            objectName: "name"
            Layout.fillWidth: true
            level: 5
            text: header.title
            elide: Text.ElideRight
            opacity: header.strength
            color: header.needsMe ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.textColor
        }

        PlasmaComponents3.Label {
            text: Labels.sectionCountText(header.entry.visible, header.entry.total)
            color: Kirigami.Theme.disabledTextColor
        }
    }
}
