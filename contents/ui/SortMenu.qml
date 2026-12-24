import QtQuick
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents3

import "labels.js" as Labels
import "filters.js" as Filters

// Popup sort menu (_uiux S7b): the five orders as exclusive checkable items,
// the current one checked. Sections stay fixed; the order applies inside each
// section. The items are created once and `checked` follows `current` through
// a binding (a click's own toggle does not remove it). Rebuilding the items on
// every change would destroy the triggered item inside its own onTriggered,
// before the menu's close handler runs, so the menu would stay open.
PlasmaComponents3.Menu {
    id: sortMenu

    property string current: "priority"

    signal sortRequested(string order)

    QQC2.ButtonGroup {
        id: orderGroup
        exclusive: true
    }

    Instantiator {
        model: Filters.SORT_ORDERS
        delegate: PlasmaComponents3.MenuItem {
            required property var modelData
            checkable: true
            checked: modelData === sortMenu.current
            QQC2.ButtonGroup.group: orderGroup
            text: Labels.sortText(modelData)
            onTriggered: sortMenu.sortRequested(modelData)
        }
        onObjectAdded: (index, object) => sortMenu.insertItem(index, object)
        onObjectRemoved: (index, object) => sortMenu.removeItem(object)
    }
}
