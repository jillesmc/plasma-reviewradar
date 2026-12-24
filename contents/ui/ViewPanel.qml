import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "labels.js" as Labels
import "filters.js" as Filters

// View panel, opened from the header's View button: three grouping levels and
// the sort order, each a labelled drop-down. A choice is only requested; the
// owner stores it and the drop-downs follow `groupBy` and `sortOrder`, so the
// panel stays open. Esc or a click outside closes it.
PlasmaComponents3.Popup {
    id: panel

    // Stored form (Filters.normalizeGroupBy).
    property var groupBy: ["status"]
    property string sortOrder: "priority"

    signal groupLevelRequested(int level, string dimension)
    signal sortRequested(string order)

    readonly property var labels: [i18n("Group by"), i18n("Then by"), i18n("Then by"), i18n("Sort by")]

    // Modal, with a transparent dimmer: in the Plasma 5.27 popup window a click
    // outside is caught only by the dimmer item. Without it the panel stays open
    // and the click opens the list row below it.
    modal: true
    dim: true
    QQC2.Overlay.modal: Item {}
    focus: true
    margins: Kirigami.Units.smallSpacing
    onOpened: choosers.itemAt(0).forceActiveFocus()

    contentItem: GridLayout {
        columns: 2
        columnSpacing: Kirigami.Units.smallSpacing
        rowSpacing: Kirigami.Units.smallSpacing

        Repeater {
            model: panel.labels
            delegate: PlasmaComponents3.Label {
                required property int index
                required property string modelData
                Layout.row: index
                Layout.column: 0
                Layout.alignment: Qt.AlignRight
                text: i18nc("label of a drop-down", "%1:", modelData)
                // The drop-down carries this text as its accessible name.
                Accessible.ignored: true
            }
        }

        Repeater {
            id: choosers
            model: panel.labels
            delegate: PlasmaComponents3.ComboBox {
                id: chooser

                required property int index
                required property string modelData
                readonly property bool isSort: index === Filters.MAX_LEVELS
                readonly property var level: isSort ? null : Filters.groupLevels(panel.groupBy)[index]
                readonly property string value: isSort ? panel.sortOrder : level.value
                // A string, so the model is rebuilt only when the options really
                // change, never by the drop-down's own choice.
                readonly property string options: (isSort ? Filters.SORT_ORDERS : level.options).join(",")

                // A choice and a new model both overwrite currentIndex, so a
                // binding on it would not hold.
                function sync() {
                    currentIndex = options.split(",").indexOf(value);
                }

                objectName: "chooser" + index
                Layout.row: index
                Layout.column: 1
                Layout.fillWidth: true
                // Fixed size: the control's own implicit size bindings loop on Plasma 6.8.
                implicitWidth: Kirigami.Units.gridUnit * 10
                implicitHeight: implicitContentHeight + topPadding + bottomPadding
                enabled: isSort || level.enabled
                model: options.split(",").map(key => isSort ? Labels.sortText(key) : Labels.dimensionText(key))
                Accessible.name: modelData
                Accessible.description: isSort ? "" : i18n("Level %1", index + 1)

                onModelChanged: sync()
                onValueChanged: sync()
                Component.onCompleted: sync()
                onActivated: at => {
                    const choice = options.split(",")[at];
                    if (isSort)
                        panel.sortRequested(choice);
                    else
                        panel.groupLevelRequested(index, choice);
                }
            }
        }
    }
}
