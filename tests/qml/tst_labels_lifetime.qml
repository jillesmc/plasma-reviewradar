import QtQuick
import QtTest

import "../../contents/ui/labels.js" as Labels

// R1-001: labels.js is a `.pragma library` shared by every widget instance and
// settings page in one engine. A page installs i18n functions that live in its
// QML context; when the settings dialog destroys the page (pageStack.replace),
// those functions throw "ReferenceError: i18n is not defined". Each installer
// uninstalls itself on destruction, so the last live installer is used instead.
TestCase {
    id: suite
    name: "LabelsLifetime"

    // The widget's own translator (main.qml), alive for the whole test.
    function baseTr(text, ...args) {
        return "B:" + text;
    }

    // A settings page: its translator closes over the page's QML context, like
    // the closures the pages used to install; creation-time bindings call Labels
    // before the page's own install, as configNotifications' section titles do.
    Component {
        id: pageComponent
        Item {
            id: page
            property string prefix: "P:"
            readonly property string early: Labels.reasonText({ code: "ci_failing" })
            function pageTr(text, ...args) {
                return page.prefix + text;
            }
            Component.onCompleted: Labels.install((...a) => pageTr(...a), (c, ...a) => pageTr(...a),
                                                  (s, p, n, ...a) => pageTr(n === 1 ? s : p), page)
            Component.onDestruction: Labels.uninstall(page)
        }
    }

    function init() {
        Labels.install(null, null, null);
        Labels.install((...a) => baseTr(...a), (c, ...a) => baseTr(...a),
                       (s, p, n, ...a) => baseTr(n === 1 ? s : p), suite);
    }

    function cleanup() {
        Labels.install(null, null, null);
    }

    function dropPage(item) {
        item.destroy();
        wait(0);
    }

    function test_page_translator_is_used_while_alive() {
        const page = pageComponent.createObject(suite);
        compare(Labels.reasonText({ code: "ci_failing" }), "P:CI failing");
        dropPage(page);
    }

    function test_destroyed_page_falls_back_to_the_live_installer() {
        dropPage(pageComponent.createObject(suite));
        // Threw "ReferenceError: pageTr is not defined" while the dead page stayed installed.
        compare(Labels.reasonText({ code: "ci_failing" }), "B:CI failing");
        compare(Labels.mutedText({ repo: "o/r", number: 1, title: "t" }), "B:%1#%2 · %3");
        compare(Labels.summaryTitle({ kind: "coalesced", counts: { needs_me: 2 } }), "B:%1 items need you");
    }

    function test_next_page_creation_bindings_after_a_destroyed_page() {
        dropPage(pageComponent.createObject(suite));
        const next = pageComponent.createObject(suite, { prefix: "N:" });
        // Evaluated before `next` installs: the base translator, not the dead page's.
        compare(next.early, "B:CI failing");
        compare(Labels.reasonText({ code: "ci_failing" }), "N:CI failing");
        dropPage(next);
        compare(Labels.reasonText({ code: "ci_failing" }), "B:CI failing");
    }

    function test_removing_one_of_two_instances_keeps_the_other() {
        const first = pageComponent.createObject(suite, { prefix: "1:" });
        const second = pageComponent.createObject(suite, { prefix: "2:" });
        compare(Labels.reasonText({ code: "ci_failing" }), "2:CI failing");
        dropPage(first); // not the active one: the active one stays
        compare(Labels.reasonText({ code: "ci_failing" }), "2:CI failing");
        dropPage(second);
        compare(Labels.reasonText({ code: "ci_failing" }), "B:CI failing");
    }

    function test_reinstalling_an_owner_does_not_duplicate_it() {
        const page = pageComponent.createObject(suite);
        Labels.install((...a) => "R:" + a[0], (c, ...a) => "R:" + a[0], (s, p, n) => "R:" + s, page);
        compare(Labels.reasonText({ code: "ci_failing" }), "R:CI failing");
        dropPage(page);
        compare(Labels.reasonText({ code: "ci_failing" }), "B:CI failing");
    }

    function test_uninstalling_everything_restores_the_fallback() {
        Labels.uninstall(suite);
        compare(Labels.reasonText({ code: "ci_failing" }), "CI failing");
    }
}
