import QtQuick
import QtTest
import org.kde.plasma.plasmoid

// IT-506, IT-507 (US-505) on Plasma 6: the real Favorites settings page with the real backend.
// Run only by tests/test_config_page.py, which seeds a private state directory and puts the
// stub Plasmoid of docker/plasma5/config-smoke/imports on the import path. The Plasma 5 twin
// is in docker/plasma5/config-smoke/tst_config.qml.
TestCase {
    id: suite
    name: "ConfigFavorites"
    when: windowShown
    visible: true // TestCase hides itself, and `visible` of the page's items follows it

    width: 900
    height: 700

    // Same names as the KLocalizedContext functions a Plasma shell injects.
    function fill(text, args) {
        return String(text).replace(/%(\d+)/g, (m, n) => args[n - 1] !== undefined ? String(args[n - 1]) : m);
    }
    function i18n(text, ...args) {
        return fill(text, args);
    }

    Item {
        id: host
        anchors.fill: parent
    }

    function findObject(root, test) {
        const pending = [root];
        while (pending.length) {
            const object = pending.shift();
            if (!object)
                continue;
            if (object !== root && test(object))
                return object;
            for (const list of [object.data, object.children]) {
                if (list)
                    for (let i = 0; i < list.length; ++i)
                        pending.push(list[i]);
            }
        }
        return null;
    }

    function openPage() {
        const component = Qt.createComponent("../../contents/ui/configFavorites.qml");
        compare(component.status, Component.Ready, component.errorString());
        const page = component.createObject(host, { width: host.width, height: host.height, cfg_favoriteRepos: [] });
        verify(page !== null);
        return page;
    }

    // The part of the Favorites page with this objectName.
    function part(page, name) {
        const found = findObject(page, o => o.objectName === name);
        verify(found !== null, "configFavorites: no " + name);
        return found;
    }

    function type(field, text) {
        mouseClick(field);
        field.selectAll();
        for (let i = 0; i < text.length; ++i)
            keyClick(text.charAt(i));
        compare(field.text, text);
    }

    // IT-506 (US-505): suggestions, a typed repository, an invalid one, a repeat, Remove.
    // Same steps in docker/plasma5/config-smoke/tst_config.qml.
    function test_favorites() {
        Plasmoid.configuration = { ghHost: "github.com", favoriteRepos: [] };
        const page = openPage();
        const field = part(page, "field"), add = part(page, "addButton"), invalid = part(page, "invalidMessage");
        const popup = field.data ? findObject(field, o => o.objectName === "suggestions") : null;
        verify(popup !== null, "configFavorites: no suggestions popup");
        const list = () => Array.prototype.slice.call(page.cfg_favoriteRepos);
        tryVerify(() => page.tracked.length > 0, 15000, "configFavorites: radar.py state never answered");
        verify(page.tracked.indexOf("acme/web") >= 0);
        compare(part(page, "none").visible, true);
        compare(field.placeholderText, "owner/repo");

        type(field, "acme");
        compare([invalid.visible, add.enabled], [true, false]);
        keyClick(Qt.Key_Return);
        compare(list(), []);
        type(field, "acme/");
        compare([invalid.visible, add.enabled], [true, false]);
        compare(invalid.text, "Use owner/repo");

        // Pick a suggestion with the keyboard; it is not suggested again.
        type(field, "ACME/w");
        tryCompare(popup, "opened", true);
        compare(popup.contentItem.model, ["acme/web"]);
        keyClick(Qt.Key_Down);
        keyClick(Qt.Key_Return);
        compare(list(), ["acme/web"]);
        compare(field.text, "");
        tryCompare(popup, "visible", false);
        type(field, "acme/w");
        compare(popup.contentItem.count, 0);
        tryCompare(popup, "visible", false);
        // Escape closes the suggestions and keeps the text.
        type(field, "acme/a");
        tryCompare(popup, "opened", true);
        keyClick(Qt.Key_Escape);
        tryCompare(popup, "visible", false);
        compare(field.text, "acme/a");
        // Enter adds what is typed while no suggestion is selected.
        type(field, "acme/ap");
        tryCompare(popup, "opened", true);
        keyClick(Qt.Key_Return);
        compare(list(), ["acme/web", "acme/ap"]);
        mouseClick(part(page, "remove acme/ap"));
        compare(list(), ["acme/web"]);
        // Pick one with the mouse.
        type(field, "acme/a");
        tryCompare(popup, "opened", true);
        tryVerify(() => popup.contentItem.itemAtIndex(0) !== null);
        mouseClick(popup.contentItem.itemAtIndex(0));
        compare(list(), ["acme/web", "acme/api"]);

        // A repository that is not tracked, then the same one in another letter case.
        type(field, "octo-org/new.repo");
        compare([invalid.visible, add.enabled], [false, true]);
        mouseClick(add);
        compare(list(), ["acme/web", "acme/api", "octo-org/new.repo"]);
        type(field, "Octo-Org/New.repo");
        keyClick(Qt.Key_Return);
        compare(list(), ["acme/web", "acme/api", "octo-org/new.repo"]);
        compare(field.text, "");
        const remove = part(page, "remove acme/api");
        tryVerify(() => remove.width > 0);
        mouseClick(remove);
        compare(list(), ["acme/web", "octo-org/new.repo"]);
        compare(part(page, "none").visible, false);

        // IT-507: the popup changes the stored list while these edits are not applied.
        const store = repos => {
            Plasmoid.configuration = Object.assign({}, Plasmoid.configuration, { favoriteRepos: repos });
        };
        store(["acme/cli"]);
        compare(list(), ["acme/web", "octo-org/new.repo", "acme/cli"]);
        store(["acme/cli", "acme/infra"]);
        store(["acme/infra"]);
        compare(list(), ["acme/web", "octo-org/new.repo", "acme/infra"]);
        store(list());                                         // Apply
        compare(list(), ["acme/web", "octo-org/new.repo", "acme/infra"]);
        page.destroy();
        wait(50);
        store([]);

        // The tracked repositories cannot be read: no suggestions, typing works.
        Plasmoid.id = 999;
        const page2 = openPage();
        const field2 = part(page2, "field");
        wait(1500);
        compare(page2.tracked, []);
        type(field2, "acme/web");
        compare(findObject(field2, o => o.objectName === "suggestions").visible, false);
        keyClick(Qt.Key_Return);
        compare(Array.prototype.slice.call(page2.cfg_favoriteRepos), ["acme/web"]);
        page2.destroy();
        Plasmoid.id = 1;
    }
}
