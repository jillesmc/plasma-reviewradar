import QtQuick
import QtTest

// Choosing an entry closes the sort menu and the filter menu, and the checked
// state follows the saved value. Runs against the real SortMenu.qml and
// FilterMenu.qml (MenuHost.qml); skipped where Plasma components are missing.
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

    function checkedValues(menu, count) {
        const out = [];
        for (let i = 0; i < count; ++i) {
            const item = menu.itemAt(i);
            if (item && item.checked)
                out.push(i);
        }
        return out;
    }

    function test_sort_choice_closes_menu() {
        const menu = host.sortMenu;
        menu.popup(host.anchorItem, 0, 0);
        tryCompare(menu, "opened", true);
        compare(checkedValues(menu, 5), [0]);                  // priority
        mouseClick(menu.itemAt(2));                            // oldest
        compare(menu.current, "oldest");
        tryCompare(menu, "visible", false);
        compare(checkedValues(menu, 5), [2]);
        // The checked state keeps following `current` after a click.
        menu.current = "repo";
        compare(checkedValues(menu, 5), [3]);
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
}
