import QtQuick
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents3

import "labels.js" as Labels
import "filters.js" as Filters

// Popup sort menu (_uiux S7b): the five orders as exclusive checkable items,
// the current one checked. Sections stay fixed; the order applies inside each
// section. The items are rebuilt whenever the order changes, so every checked
// state follows the saved config.
PlasmaComponents3.Menu {
    id: sortMenu

    property string current: "priority"

    signal sortRequested(string order)

    QQC2.ButtonGroup {
        id: orderGroup
        exclusive: true
    }

    Instantiator {
        model: Filters.SORT_ORDERS.map(order => ({ value: order, checked: order === sortMenu.current }))
        delegate: PlasmaComponents3.MenuItem {
            required property var modelData
            checkable: true
            checked: modelData.checked
            QQC2.ButtonGroup.group: orderGroup
            text: Labels.sortText(modelData.value)
            onTriggered: sortMenu.sortRequested(modelData.value)
        }
        onObjectAdded: (index, object) => sortMenu.insertItem(index, object)
        onObjectRemoved: (index, object) => sortMenu.removeItem(object)
    }
}
