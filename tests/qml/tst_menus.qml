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

    // IT-502: the entry names the repository of the item the menu was opened on.
    function test_it502_favorite_entry() {
        const menu = host.itemMenu;
        const entries = Array.prototype.slice.call(menu.content);
        const at = entries.findIndex(e => / favorites$/.test(e.text));
        verify(at > 0);
        const entry = entries[at];
        verify(entries.findIndex(e => e.text === "Copy checkout command") < at);
        compare(entries[at + 1].text, "Mute");
        // What popupFor() sets. Not opened for real: it is a QMenu, and on Qt 5
        // qmltestrunner has no QApplication, so showing a widget crashes it.
        const open = repo => {
            menu.item = { id: "1", kind: "pr", repo: repo, number: 1, url: "" };
        };
        open("acme/api");
        compare(entry.text, "Add acme/api to favorites");
        compare(String(entry.icon), "starred-symbolic");
        entry.clicked();
        compare(menu.favorites, ["acme/api"]);
        compare(entry.text, "Remove acme/api from favorites");
        compare(String(entry.icon), "non-starred-symbolic");
        open("acme/web");
        compare(entry.text, "Add acme/web to favorites");
        open("ACME/api");                                      // another letter case, the same favorite
        compare(entry.text, "Remove ACME/api from favorites");
        entry.clicked();
        compare(menu.favorites, []);
        compare(host.favoriteRequests, ["acme/api", "ACME/api"]);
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
