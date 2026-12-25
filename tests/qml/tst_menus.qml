import QtQuick
import QtTest

// Choosing an entry closes the filter menu, and the checked state follows the
// saved value; a right-click on a row only asks for the row menu. Runs against the
// real FilterMenu.qml and ItemRow.qml (MenuHost.qml); skipped where Plasma
// components are missing.
TestCase {
    id: testCase
    name: "Menus"

    property var host: null

    function init() {
        if (Qt.createComponent("PlasmaProbe.qml").status !== Component.Ready)
            skip("org.kde.plasma.components is not installed");
        const component = Qt.createComponent("MenuHost.qml");
        verify(component.status === Component.Ready, component.errorString());
        host = component.createObject(null);
        verify(host);
        tryVerify(() => host.active || host.visible);
    }

    function cleanup() {
        if (host)
            host.destroy();
        host = null;
    }

    function test_filter_toggle_closes_menu() {
        const menu = host.filterMenu;
        menu.popup(host.anchorItem, 0, 0);
        tryCompare(menu, "opened", true);
        const types = menu.itemAt(0).subMenu;                  // "Type" group
        verify(types);
        menu.itemAt(0).triggered();                            // open the submenu
        tryCompare(types, "opened", true);
        mouseClick(types.itemAt(1));                           // Issues
        compare(menu.filters.types, ["issue"]);
        tryCompare(menu, "visible", false);
        tryCompare(types, "visible", false);
        compare(types.itemAt(1).checked, true);
        compare(types.itemAt(0).checked, false);
        // Toggling it off again from the saved value unchecks it.
        menu.toggleRequested("types", "issue");
        compare(types.itemAt(1).checked, false);
    }

    function test_row_right_click_only_opens_the_menu() {
        const row = host.itemRow;
        tryVerify(() => row.height > 20 && row.height === row.implicitHeight);
        mouseClick(row, 40, 10, Qt.RightButton);
        compare(host.rowRequests, ["menu 40,10"]);
        mouseClick(row, 40, 10);
        compare(host.rowRequests, ["menu 40,10", "open 1"]);
    }
}
