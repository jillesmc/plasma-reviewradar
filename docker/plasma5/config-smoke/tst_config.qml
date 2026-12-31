import QtQuick 2.15
import QtTest 1.15
import org.kde.plasma.core 2.0 as PlasmaCore
import org.kde.plasma.plasmoid 2.0

import "package.js" as Pkg

// IT-205: every settings page of the built Plasma 5 package loads, maps its
// cfg_ properties to main.xml keys, and saves/applies them the way the Plasma
// config dialog does (cfg_<key> <-> Plasmoid.configuration[key]). Run by
// docker/plasma5/config-smoke.sh, which writes package.js (package URL, main.xml
// defaults, a muted item id seeded in RADAR_STATE_DIR) and fails on any QML
// error or warning from the package. Plasmoid and org.kde.plasma.configuration
// are stubs (imports/): the real ones exist only inside a Plasma shell.
TestCase {
    id: suite
    name: "ConfigPages"
    when: windowShown

    width: 900
    height: 700

    // Same names as the KLocalizedContext functions a Plasma shell injects.
    function fill(text, args) {
        return String(text).replace(/%(\d+)/g, (m, n) => args[n - 1] !== undefined ? String(args[n - 1]) : m);
    }
    function i18n(text, ...args) {
        return fill(text, args);
    }
    function i18nc(context, text, ...args) {
        return fill(text, args);
    }
    function i18np(singular, plural, count, ...args) {
        return fill(count === 1 ? singular : plural, [count].concat(args));
    }

    Item {
        id: host
        anchors.fill: parent
    }

    // Values the save/apply round trip writes, per main.xml type.
    function sampleValue(key) {
        const value = Pkg.DEFAULTS[key];
        if (typeof value === "boolean")
            return !value;
        if (typeof value === "number")
            return 180; // inside every interval's min..max (60..600, 120..3600)
        if (Array.isArray(value))
            return ["octo-org/sample"];
        return key.endsWith("Source") ? "file:/tmp/config-smoke.oga" : "example.test";
    }

    function same(a, b) {
        return JSON.stringify(Array.isArray(a) ? Array.prototype.slice.call(a) : a)
            === JSON.stringify(Array.isArray(b) ? Array.prototype.slice.call(b) : b);
    }

    function cfgKeys(page) {
        const keys = [];
        for (const name in page) {
            // cfg_<key>Changed signals are functions; keys like notifyChanged are not.
            if (name.indexOf("cfg_") === 0 && !name.endsWith("Default") && typeof page[name] !== "function")
                keys.push(name.slice(4));
        }
        return keys;
    }

    function findObject(root, test) {
        const pending = [root];
        while (pending.length) {
            const object = pending.shift();
            if (!object)
                continue;
            if (object !== root && test(object))
                return object;
            for (const list of [object.data, object.resources, object.children]) {
                if (list)
                    for (let i = 0; i < list.length; ++i)
                        pending.push(list[i]);
            }
        }
        return null;
    }

    property var categories: []

    function initTestCase() {
        Plasmoid.configuration = Object.assign({}, Pkg.DEFAULTS);
        const model = Qt.createComponent(Pkg.PACKAGE + "/contents/config/config.qml");
        compare(model.status, Component.Ready, model.errorString());
        const object = model.createObject(suite);
        verify(object !== null, "config.qml did not instantiate");
        const list = [];
        for (let i = 0; i < object.categories.length; ++i)
            list.push({ name: object.categories[i].name, source: object.categories[i].source });
        categories = list;
        compare(categories.map(c => c.source).join(","),
                "configGeneral.qml,configScope.qml,configFavorites.qml,configNotifications.qml,configMuted.qml");
    }

    // Load: create the page and hand it the configuration (Plasma's AppletConfiguration).
    function openPage(source) {
        Plasmoid.configuration = Object.assign({}, Pkg.DEFAULTS);
        const component = Qt.createComponent(Pkg.PACKAGE + "/contents/ui/" + source);
        tryVerify(() => component.status !== Component.Loading, 5000);
        compare(component.status, Component.Ready, source + ": " + component.errorString());
        const page = component.createObject(host, { width: host.width, height: host.height });
        verify(page !== null, source + " did not instantiate");
        for (const key in Pkg.DEFAULTS) {
            if (("cfg_" + key) in page)
                page["cfg_" + key] = Pkg.DEFAULTS[key];
            if (("cfg_" + key + "Default") in page)
                page["cfg_" + key + "Default"] = Pkg.DEFAULTS[key];
        }
        return page;
    }

    // Leave the page the way the Plasma 5 dialog does when another page is chosen:
    // it is destroyed, together with the i18n functions it installed into labels.js.
    function closePage(page) {
        page.destroy();
        wait(50);
    }

    // Save/apply: every cfg_ property is a main.xml key, takes a new value and
    // is written back to the configuration like the dialog's Apply button.
    function checkSaveApply(source, page) {
        const keys = cfgKeys(page);
        verify(keys.length > 0 || source === "configMuted.qml", source + ": no cfg_ properties");
        for (const key of keys) {
            verify(Pkg.DEFAULTS.hasOwnProperty(key), source + ": cfg_" + key + " has no main.xml entry");
            page["cfg_" + key] = sampleValue(key);
        }
        const applied = Object.assign({}, Plasmoid.configuration);
        for (const key of keys)
            applied[key] = page["cfg_" + key];
        Plasmoid.configuration = applied;
        for (const key of keys)
            verify(same(Plasmoid.configuration[key], sampleValue(key)),
                   source + ": cfg_" + key + " applied " + JSON.stringify(Plasmoid.configuration[key]));
        console.log("config-smoke: " + source + " saves " + (keys.length ? keys.join(", ") : "(no keys)"));
    }

    function test_1_general() {
        const page = openPage("configGeneral.qml");
        // `radar.py state` through the page's executable DataSource (seeded state).
        tryVerify(() => page.radarState !== null, 15000, "configGeneral: radar.py state never answered");
        verify(page.radarState.error === undefined, JSON.stringify(page.radarState.error));
        console.log("config-smoke: configGeneral state lastCost=" + JSON.stringify(page.radarState.rate
            ? page.radarState.rate.lastCost : null));
        checkSaveApply("configGeneral.qml", page);
        closePage(page);
    }

    function test_2_scope() {
        const page = openPage("configScope.qml");
        checkSaveApply("configScope.qml", page);
        closePage(page);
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
    // Same steps in tests/plasma6/tst_config_favorites.qml.
    function test_2_favorites() {
        suite.visible = true; // as in test_3_notifications_system_mute
        const page = openPage("configFavorites.qml");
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
        checkSaveApply("configFavorites.qml", page);
        closePage(page);

        // The tracked repositories cannot be read: no suggestions, typing works.
        Plasmoid.id = 999;
        const page2 = openPage("configFavorites.qml");
        const field2 = part(page2, "field");
        wait(1500);
        compare(page2.tracked, []);
        type(field2, "acme/web");
        compare(findObject(field2, o => o.objectName === "suggestions").visible, false);
        keyClick(Qt.Key_Return);
        compare(Array.prototype.slice.call(page2.cfg_favoriteRepos), ["acme/web"]);
        closePage(page2);
        Plasmoid.id = 1;
        suite.visible = false;
    }

    function test_3_notifications() {
        const page = openPage("configNotifications.qml");
        // check-sound (player availability) and list-sounds (system sound list).
        tryVerify(() => page.soundCheck !== null, 15000, "configNotifications: check-sound never answered");
        tryVerify(() => page.themeSounds.length > 0, 15000, "configNotifications: list-sounds never answered");
        console.log("config-smoke: canberra-gtk-play available=" + page.soundCheck.available
            + "; " + page.themeSounds.length + " system sounds from " + page.soundFolder
            + " (first: " + page.themeSounds[0].id + ")");
        // A missing custom file is reported (File not found).
        page.setSource("needs_me", "file:/nonexistent/config-smoke.oga");
        tryVerify(() => page.fileChecks["/nonexistent/config-smoke.oga"] === false, 15000,
                  "configNotifications: check-sound --file never answered");
        // Custom file dialog: Qt.labs.platform when installed, else QtQuick.Dialogs 1.3.
        // With no custom file it opens in the theme folder.
        page.cfg_soundNeedsMeSource = "";
        page.chooseFile("needs_me");
        const dialog = page.fileDialog;
        verify(dialog !== null, "configNotifications: no FileDialog");
        compare(page.fileDialogPreselects, Pkg.LABS_PLATFORM,
                "configNotifications: dialog kind (Qt.labs.platform installed: " + Pkg.LABS_PLATFORM + ")");
        compare(String(dialog.folder), "file://" + page.soundFolder);
        const bell = page.soundFolder + "/bell.oga";
        if (Pkg.LABS_PLATFORM) {
            // qmltestrunner has no Qt.labs.platform dialog implementation ("No native
            // FileDialog implementation available"), so the dialog cannot show here; the
            // folder and file it is asked to open are checked.
            compare(String(dialog.currentFile), "");
            console.log("config-smoke: Qt.labs.platform file dialog asked to open " + dialog.folder);
            dialog.close();
            // With a custom file: that file preselected, in its folder (as on Plasma 6).
            page.cfg_soundNeedsMeSource = "file:" + bell;
            page.chooseFile("needs_me");
            compare(String(dialog.currentFile), "file://" + bell, "configNotifications: current file preselected");
            compare(String(dialog.folder), "file://" + page.soundFolder);
            console.log("config-smoke: Qt.labs.platform file dialog asked to preselect " + dialog.currentFile);
            dialog.close();
        } else {
            // Fallback: the QtQuick.Dialogs 1.3 dialog shows, in the current file's folder.
            tryVerify(() => dialog.visible, 5000, "configNotifications: fallback file dialog did not open");
            console.log("config-smoke: QtQuick.Dialogs fallback file dialog opened in " + dialog.folder);
            dialog.close();
            page.cfg_soundNeedsMeSource = "file:" + bell;
            page.chooseFile("needs_me");
            tryVerify(() => dialog.visible, 5000, "configNotifications: fallback file dialog did not reopen");
            compare(String(dialog.folder), "file://" + page.soundFolder);
            dialog.close();
        }
        page.cfg_soundNeedsMeSource = Pkg.DEFAULTS.soundNeedsMeSource;
        // Test plays through canberra-gtk-play (detached; no audio device in the container).
        page.test("", "needs_me");
        checkSaveApply("configNotifications.qml", page);
        closePage(page);
    }

    // Shell commands for the fake pw-metadata (tests/fake_pw_metadata.sh).
    PlasmaCore.DataSource {
        id: shell
        property int finished: 0
        engine: "executable"
        onNewData: {
            disconnectSource(sourceName);
            finished += 1;
        }
    }

    property int shellRuns: 0
    function sh(command) {
        shellRuns += 1;
        shell.connectSource("RUN=" + shellRuns + "; " + command);
        tryCompare(shell, "finished", shellRuns, 10000);
    }

    // What the system says from now on: "true", "false" or "unknown", after `delay` seconds.
    function setSystemMute(mute, delay) {
        sh("echo " + mute + " " + (delay || 0) + " > \"$FAKE_PW_STATE\"");
    }

    // IT-305 (US-307): the message shows only for `muted: true`, and Test refreshes it.
    // Same steps as tests/plasma6/tst_config_notifications.qml.
    function test_3_notifications_system_mute() {
        suite.visible = true; // TestCase hides itself, and `visible` of the page's items follows it
        setSystemMute("true");
        const page = openPage("configNotifications.qml");
        const message = findObject(page, o => o.text !== undefined && String(o.text).indexOf("Audio Volume") >= 0
                                              && o.type !== undefined);
        verify(message !== null, "configNotifications: no system mute message");
        const button = findObject(page, o => o.text === "Test" && typeof o.clicked === "function");
        verify(button !== null, "configNotifications: no Test button");
        tryCompare(message, "visible", true, 15000);
        tryCompare(page, "lastAnswer", page.lastCheck, 15000);

        function pressTest() {
            button.clicked();
            tryCompare(page, "lastAnswer", page.lastCheck, 15000);
        }
        setSystemMute("false");
        pressTest();
        compare(message.visible, false);
        setSystemMute("true");
        pressTest();
        compare(message.visible, true);
        setSystemMute("unknown");
        pressTest();
        compare(message.visible, false);

        // Unmute while a check that saw the mute is still running: its late answer is dropped.
        setSystemMute("true", 1);
        button.clicked();
        sh("until [ -e \"$FAKE_PW_STATE.read\" ]; do sleep 0.05; done");
        setSystemMute("false");
        pressTest();
        compare(message.visible, false);
        wait(1500);
        compare(message.visible, false);
        closePage(page);
        suite.visible = false;
    }

    function test_4_muted() {
        const page = openPage("configMuted.qml");
        tryVerify(() => page.status !== "loading", 15000, "configMuted: radar.py state never answered");
        compare(page.status, "ready", page.errorDetail);
        const model = page.view.model;
        compare(model.count, 1, "configMuted: the seeded muted item is listed");
        compare(model.get(0).itemId, Pkg.MUTED_ID);
        // The row shows `repo#number · title` (Labels.mutedText) after the pages
        // opened before it were destroyed.
        const row = model.get(0);
        const expected = row.repo + "#" + row.number + " · " + row.title;
        tryVerify(() => page.view.itemAtIndex(0) !== null, 5000, "configMuted: row not created");
        const label = page.view.itemAtIndex(0).contentItem.children[0];
        compare(label.text, expected, "configMuted: row label");
        // Unmute runs `act unmute` and the row disappears once the backend confirms.
        page.unmute(Pkg.MUTED_ID);
        tryVerify(() => page.status === "ready" && model.count === 0, 15000, "configMuted: unmute not applied");
        console.log("config-smoke: configMuted listed and unmuted " + Pkg.MUTED_ID);
        checkSaveApply("configMuted.qml", page);
        closePage(page);
    }
}
