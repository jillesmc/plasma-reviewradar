import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "filters.js" as Filters
import "labels.js" as Labels

// One tracked item: type icon, repository, bold #n and title (2 lines beside the
// number, then elided), reason chips, the change line, relative time and the changed
// dot. What the group headers above it already say is left out (`groupBy`), but stays
// in the tooltip and the accessible name, which have the full owner/repo#n. The
// icon and text line up with the innermost header. Click or
// Enter opens it (and marks it seen); the hover action or Space marks it seen.
// The More button, a right-click or the Menu key opens the row menu (ItemMenu).
PlasmaComponents3.ItemDelegate {
    id: row

    // JSON text of the snapshot item.
    required property string json
    // Grouping of the list, comma-separated.
    property string groupBy: "none"
    // Current row of a list that has the keyboard focus.
    property bool current: false
    property double nowMs: Date.now()

    signal openRequested(var item)
    signal markSeenRequested(string itemId)
    // x/y are NaN to open below `anchor` (More button), else a point in `anchor`.
    signal menuRequested(var anchor, real x, real y)

    readonly property var item: JSON.parse(json)
    readonly property bool isPr: item.kind === "pr"
    readonly property string terminal: item.terminal || (item.state !== "OPEN" ? item.state : "")
    readonly property string titleText: item.title || ""
    readonly property string refText: Labels.itemRefText(item)
    readonly property string numberText: Labels.itemNumberText(item)
    // "" below a repository header.
    readonly property string repoText: Labels.itemRepoText(item, groupBy)
    readonly property string changeLine: item.changed ? Labels.changeLine(item.change) : ""
    readonly property bool canMarkSeen: item.changed
        || (item.reasons || []).some(r => r.code === "new_comment" || r.code === "assigned")
    // Every chip, for the tooltip and screen readers; the row shows visibleChips.
    readonly property var chips: {
        const out = Labels.reasonChips(item, groupBy);
        const reasons = item.reasons || [];
        if (terminal === "MERGED" || terminal === "CLOSED")
            out.push({ text: Labels.terminalText(terminal), tone: terminal === "MERGED" ? "positive" : "disabled" });
        if (item.isDraft)
            out.push({ text: i18n("Draft"), tone: "disabled" });
        if (!reasons.some(r => r.code === "team_review")) {
            for (const team of (item.teams || []))
                out.push({ text: i18n("Team: @%1", team), tone: "disabled" });
        }
        return out;
    }
    readonly property var visibleChips: chips.filter(c => !c.inHeader)
    // A type header says PR or issue, but not merged or closed.
    readonly property bool showIcon: terminal === "MERGED" || terminal === "CLOSED" || !Filters.groupsBy(groupBy, "type")
    readonly property string typeIcon: {
        if (terminal === "MERGED")
            return "vcs-merge";
        if (terminal === "CLOSED")
            return "dialog-cancel";
        return isPr ? "vcs-merge-request" : "data-information";
    }

    function toneColor(tone) {
        if (tone === "negative")
            return Kirigami.Theme.negativeTextColor;
        if (tone === "positive")
            return Kirigami.Theme.positiveTextColor;
        return Kirigami.Theme.disabledTextColor;
    }

    height: implicitHeight
    clip: true
    highlighted: current

    Behavior on height {
        NumberAnimation { duration: Kirigami.Units.shortDuration; easing.type: Easing.InOutQuad }
    }

    Accessible.role: Accessible.Button
    Accessible.name: [refText, titleText].concat(chips.map(c => c.text)).concat(changeLine ? [changeLine] : []).join(", ")

    onClicked: openRequested(item)

    // Not a TapHandler: on Qt 5.15 a handler makes the row accept every button, so
    // the right-click would also be a click, which opens the item.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: mouse => row.menuRequested(row, mouse.x, mouse.y)
    }

    readonly property string toolTipText: {
        const lines = [refText, titleText];
        if (item.author)
            lines.push(i18n("By @%1", item.author));
        if (item.updatedAt)
            lines.push(i18n("Updated %1", Labels.formatDateTime(item.updatedAt)));
        const reasons = chips.map(c => c.text).join(i18nc("list separator", ", "));
        if (reasons !== "")
            lines.push(reasons);
        return lines.join("\n");
    }
    PlasmaComponents3.ToolTip.text: toolTipText
    PlasmaComponents3.ToolTip.visible: hovered && !markSeenButton.hovered && !moreButton.hovered
    PlasmaComponents3.ToolTip.delay: Kirigami.Units.toolTipDelay

    // Read-only tag: theme-colored 1 px border and text (Kirigami.Chip is interactive and oversized).
    component Chip: Rectangle {
        id: chip
        property string text
        property color tone: Kirigami.Theme.disabledTextColor
        implicitWidth: chipLabel.implicitWidth + Kirigami.Units.smallSpacing * 2
        implicitHeight: chipLabel.implicitHeight + Kirigami.Units.smallSpacing
        radius: Kirigami.Units.cornerRadius
        color: "transparent"
        border.width: 1
        border.color: chip.tone

        PlasmaComponents3.Label {
            id: chipLabel
            anchors.centerIn: parent
            text: chip.text
            color: chip.tone
            font: Kirigami.Theme.smallFont
            textFormat: Text.PlainText
        }
    }

    contentItem: RowLayout {
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Icon {
            objectName: "typeIcon"
            Layout.alignment: Qt.AlignTop
            Layout.leftMargin: Filters.itemIndent(row.groupBy) * Kirigami.Units.largeSpacing
            Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
            Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
            source: row.typeIcon
            opacity: row.showIcon ? 1 : 0 // keeps its space
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing / 2

            // Explicit AlignLeft, here and in the title: it is mirrored with the layout,
            // the default alignment follows the language of the text instead.
            PlasmaComponents3.Label {
                objectName: "repo"
                Layout.fillWidth: true
                visible: text !== ""
                text: row.repoText
                horizontalAlignment: Text.AlignLeft
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                elide: Text.ElideMiddle
                textFormat: Text.PlainText
            }

            // The number is whole at any width; the title wraps beside it.
            Item {
                Layout.fillWidth: true
                implicitHeight: title.implicitHeight

                PlasmaComponents3.Label {
                    id: number
                    objectName: "number"
                    anchors {
                        left: parent.left
                        baseline: title.baseline
                    }
                    text: row.numberText
                    font.bold: true
                    textFormat: Text.PlainText
                }

                PlasmaComponents3.Label {
                    id: title
                    objectName: "title"
                    anchors {
                        top: parent.top
                        left: number.right
                        leftMargin: Kirigami.Units.smallSpacing
                        right: parent.right
                    }
                    text: row.titleText
                    horizontalAlignment: Text.AlignLeft
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                }
            }

            Flow {
                objectName: "chips"
                Layout.fillWidth: true
                Layout.topMargin: Kirigami.Units.smallSpacing / 2
                spacing: Kirigami.Units.smallSpacing
                visible: row.visibleChips.length > 0

                Repeater {
                    model: row.visibleChips
                    delegate: Chip {
                        required property var modelData
                        text: modelData.text
                        tone: row.toneColor(modelData.tone)
                    }
                }
            }

            PlasmaComponents3.Label {
                Layout.fillWidth: true
                visible: text !== ""
                text: row.changeLine
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.neutralTextColor
                elide: Text.ElideRight
                textFormat: Text.PlainText
            }
        }

        // Trailing column, flush with the right edge like the section counts: the
        // relative time and the changed dot, replaced on hover or keyboard focus by
        // the Mark seen and More buttons. Its width is always the buttons' width,
        // so the title never reflows when they appear.
        Item {
            id: trailing
            objectName: "trailing"
            readonly property bool active: row.hovered || row.highlighted
            Layout.fillHeight: true
            implicitWidth: Math.max(meta.implicitWidth, actions.implicitWidth)
            // A row is never shorter than its buttons (comfortable click target).
            implicitHeight: Math.max(meta.implicitHeight, actions.implicitHeight)

            ColumnLayout {
                id: meta
                anchors {
                    top: parent.top
                    right: parent.right
                }
                spacing: Kirigami.Units.smallSpacing
                opacity: trailing.active ? 0 : 1
                Behavior on opacity {
                    NumberAnimation { duration: Kirigami.Units.shortDuration }
                }

                PlasmaComponents3.Label {
                    Layout.alignment: Qt.AlignRight
                    text: Labels.relativeTime(row.item.updatedAt, row.nowMs)
                    font: Kirigami.Theme.smallFont
                    color: Kirigami.Theme.disabledTextColor
                }

                Rectangle {
                    Layout.alignment: Qt.AlignRight
                    implicitWidth: Kirigami.Units.smallSpacing * 2
                    implicitHeight: implicitWidth
                    radius: width / 2
                    color: Kirigami.Theme.neutralTextColor
                    visible: row.item.changed
                }
            }

            RowLayout {
                id: actions
                anchors {
                    right: parent.right
                    verticalCenter: parent.verticalCenter
                }
                spacing: 0
                opacity: trailing.active ? 1 : 0
                enabled: trailing.active
                Behavior on opacity {
                    NumberAnimation { duration: Kirigami.Units.shortDuration }
                }

                PlasmaComponents3.ToolButton {
                    id: markSeenButton
                    icon.name: "checkmark"
                    display: PlasmaComponents3.AbstractButton.IconOnly
                    text: i18n("Mark seen")
                    Accessible.name: text
                    // Kept in the layout when hidden, so More stays put at the edge.
                    opacity: row.canMarkSeen ? 1 : 0
                    enabled: row.canMarkSeen
                    activeFocusOnTab: false
                    onClicked: row.markSeenRequested(row.item.id)
                    PlasmaComponents3.ToolTip.text: i18n("Mark seen (Space)")
                    PlasmaComponents3.ToolTip.visible: hovered
                }

                PlasmaComponents3.ToolButton {
                    id: moreButton
                    icon.name: "overflow-menu"
                    display: PlasmaComponents3.AbstractButton.IconOnly
                    text: i18n("More")
                    Accessible.name: text
                    activeFocusOnTab: false
                    onClicked: row.menuRequested(moreButton, NaN, NaN)
                    PlasmaComponents3.ToolTip.text: i18n("More actions (Menu)")
                    PlasmaComponents3.ToolTip.visible: hovered
                }
            }
        }
    }
}
