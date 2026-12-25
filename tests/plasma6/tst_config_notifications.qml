import QtQuick
import QtTest
import org.kde.plasma.plasma5support as P5Support

// IT-305 (US-307) on Plasma 6: the real Notifications settings page with the real backend.
// Run only by tests/test_config_page.py, which puts a fake pw-metadata and a fake
// canberra-gtk-play first on PATH: pressing Test here must never reach a sound server.
// That is why this file is not in tests/qml. The Plasma 5 twin is in
// docker/plasma5/config-smoke/tst_config.qml.
TestCase {
    id: suite
    name: "ConfigNotifications"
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

    // Shell commands for the fake pw-metadata (tests/fake_pw_metadata.sh).
    P5Support.DataSource {
        id: shell
        property int finished: 0
        engine: "executable"
        onNewData: sourceName => {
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

    function test_system_mute_message() {
        setSystemMute("true");
        const component = Qt.createComponent("../../contents/ui/configNotifications.qml");
        compare(component.status, Component.Ready, component.errorString());
        const page = createTemporaryObject(component, host, { width: host.width, height: host.height });
        verify(page !== null);
        const message = findObject(page, o => o.text !== undefined && String(o.text).includes("Audio Volume")
                                              && o.type !== undefined);
        verify(message !== null, "no system mute message");
        const button = findObject(page, o => o.text === "Test" && typeof o.clicked === "function");
        verify(button !== null, "no Test button");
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
    }
}
