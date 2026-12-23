import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

// Popup footer: truncation notes, freshness (or the error line, which carries
// the cache timestamp) with the API budget on hover, and the account.
ColumnLayout {
    id: footer

    property var snapshot: null
    property string errorLine: ""
    property string account: ""
    property string host: ""
    property double nowMs: Date.now()

    readonly property var truncated: snapshot && snapshot.truncated ? snapshot.truncated : []

    spacing: Kirigami.Units.smallSpacing / 2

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

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.largeSpacing

        PlasmaComponents3.Label {
            id: freshness
            Layout.fillWidth: true
            text: footer.errorLine !== "" ? footer.errorLine
                : (footer.snapshot ? Labels.updatedText(footer.snapshot.fetchedAt, footer.nowMs) : "")
            font: Kirigami.Theme.smallFont
            color: footer.errorLine !== "" ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.disabledTextColor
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
