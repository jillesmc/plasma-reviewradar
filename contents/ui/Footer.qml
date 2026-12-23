import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

// Popup footer: truncation notes, the low-budget line, silenced counts
// ("4 out of scope · 2 snoozed · 1 muted", each clickable: "snoozed" lists the
// snoozed items, the others open the settings), freshness with the API budget
// on hover, and the account. Errors live in the banner above the
// list; the freshness line shows how old the cached data is.
ColumnLayout {
    id: footer

    property var snapshot: null
    property string account: ""
    property string host: ""
    property double nowMs: Date.now()

    // A silenced count other than "snoozed" was clicked: "out_of_scope" or "muted"
    // ("snoozed" if the snapshot lists no snoozed item to show).
    signal silencedClicked(string key)

    readonly property var silenced: Labels.silencedParts(snapshot ? snapshot.counts : null)
    readonly property var snoozedItems: snapshot && snapshot.silenced && snapshot.silenced.snoozed
                                        ? snapshot.silenced.snoozed : []
    readonly property var truncated: snapshot && snapshot.truncated ? snapshot.truncated : []
    readonly property string lowBudget: snapshot ? Labels.lowBudgetText(snapshot.rate) : ""

    spacing: Kirigami.Units.smallSpacing / 2

    function countClicked(key, anchor) {
        if (key === "snoozed" && snoozedItems.length > 0)
            snoozedMenu.popup(anchor, 0, anchor.height);
        else
            silencedClicked(key);
    }

    Repeater {
        model: footer.truncated
        delegate: PlasmaComponents3.Label {
            required property var modelData
            Layout.fillWidth: true
            text: Labels.truncatedText(modelData)
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.neutralTextColor
            elide: Text.ElideRight
        }
    }

    PlasmaComponents3.Label {
        Layout.fillWidth: true
        visible: footer.lowBudget !== ""
        text: footer.lowBudget
        font: Kirigami.Theme.smallFont
        color: Kirigami.Theme.neutralTextColor
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }

    // Silenced items never show in the list; the footer discloses them (US-022.AC-4).
    Flow {
        Layout.fillWidth: true
        visible: footer.silenced.length > 0
        spacing: Kirigami.Units.smallSpacing

        // The snoozed list (_uiux S8): "acme/web#310 · Flaky login test · until 22:00".
        PlasmaComponents3.Menu {
            id: snoozedMenu
            width: Math.min(implicitWidth, Kirigami.Units.gridUnit * 30)

            Instantiator {
                model: footer.snoozedItems
                delegate: PlasmaComponents3.MenuItem {
                    required property var modelData
                    icon.name: "chronometer"
                    text: Labels.snoozedEntryText(modelData, footer.nowMs)
                }
                onObjectAdded: (index, object) => snoozedMenu.insertItem(index, object)
                onObjectRemoved: (index, object) => snoozedMenu.removeItem(object)
            }
        }

        Repeater {
            model: footer.silenced
            delegate: PlasmaComponents3.Label {
                required property var modelData
                required property int index
                text: (index > 0 ? "· " : "") + modelData.text
                font: Kirigami.Theme.smallFont
                color: silencedHover.hovered ? Kirigami.Theme.linkColor : Kirigami.Theme.disabledTextColor
                textFormat: Text.PlainText
                Accessible.role: Accessible.Button
                Accessible.name: modelData.text

                HoverHandler {
                    id: silencedHover
                    cursorShape: Qt.PointingHandCursor
                }
                TapHandler {
                    onTapped: footer.countClicked(modelData.key, parent)
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.largeSpacing

        PlasmaComponents3.Label {
            id: freshness
            Layout.fillWidth: true
            text: footer.snapshot ? Labels.updatedText(footer.snapshot.fetchedAt, footer.nowMs) : ""
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            elide: Text.ElideRight
            textFormat: Text.PlainText

            HoverHandler {
                id: freshnessHover
            }
            PlasmaComponents3.ToolTip.text: footer.snapshot ? Labels.apiText(footer.snapshot.rate, footer.snapshot.nextPollAt) : ""
            PlasmaComponents3.ToolTip.visible: freshnessHover.hovered && PlasmaComponents3.ToolTip.text !== ""
            PlasmaComponents3.ToolTip.delay: Kirigami.Units.toolTipDelay
        }

        PlasmaComponents3.Label {
            text: Labels.accountText(footer.account, footer.host)
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            elide: Text.ElideMiddle
            Layout.maximumWidth: footer.width / 2
            textFormat: Text.PlainText
        }
    }
}
