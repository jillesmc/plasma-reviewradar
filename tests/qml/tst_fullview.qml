import QtQuick
import QtQuick.Layouts
import QtTest

// IT-301–IT-303: the View panel, the grouped list and its refreshes in the real
// FullView.qml (ViewHost.qml); skipped where Plasma components are missing.
TestCase {
    id: testCase
    name: "FullView"

    property var host: null
    property var list: null
    property var panel: null
    property var button: null

    function init() {
        if (Qt.createComponent("PlasmaProbe.qml").status !== Component.Ready)
            skip("org.kde.plasma.components is not installed");
        const component = Qt.createComponent("ViewHost.qml");
        verify(component.status === Component.Ready, component.errorString());
        host = component.createObject(null, { items: items(3) });
        verify(host);
        tryVerify(() => host.active || host.visible);
        list = findChild(host.view, "list");
        button = findChild(host.view, "viewButton");
        panel = findChild(host.view, "viewPanel");
        verify(list && button && panel);
        tryVerify(() => row(0) !== null);
    }

    function cleanup() {
        if (host)
            host.destroy();
        host = null;
    }

    function it(id, section, repo, kind) {
        return { id: id, kind: kind || "pr", section: section, repo: repo, number: 1, title: "Title " + id, state: "OPEN",
                 author: "octocat", relations: ["authored"], reasons: [{ code: "open" }], changed: false,
                 updatedAt: "2026-12-23T10:00:00Z" };
    }

    // One needs-me PR in acme/api, then `count` waiting ones in acme/api and one issue in acme/web.
    function items(count) {
        const out = [it("N1", "needs_me", "acme/api")];
        for (let i = 1; i <= count; ++i)
            out.push(it("W" + i, "waiting", "acme/api"));
        out.push(it("I1", "waiting", "acme/web", "issue"));
        return out;
    }

    // The list row at `index` (SectionHeader or ItemRow), or null while it does not exist.
    function row(index) {
        const slot = list.itemAtIndex(index);
        return slot ? slot.item : null;
    }

    function headerNames() {
        const out = [];
        for (let i = 0; i < list.count; ++i) {
            if (row(i) && row(i).entry)
                out.push(row(i).entry.level + " " + row(i).title);
        }
        return out;
    }

    function chooser(index) {
        return findChild(panel.contentItem, "chooser" + index);
    }

    function openPanel() {
        mouseClick(button);
        tryCompare(panel, "opened", true);
    }

    function openChooser(index) {
        mouseClick(chooser(index));
        tryCompare(chooser(index).popup, "opened", true);
    }

    function choose(index, option) {
        openChooser(index);
        const options = chooser(index).popup.contentItem;
        tryVerify(() => options.itemAtIndex(option) !== null);
        mouseClick(options.itemAtIndex(option));
        tryCompare(chooser(index).popup, "visible", false);
    }

    function texts() {
        return [0, 1, 2, 3].map(i => chooser(i).displayText);
    }

    function test_it301_choices_apply_and_panel_stays_open() {
        openPanel();
        compare(texts(), ["Status", "None", "None", "Priority"]);
        compare([0, 1, 2, 3].map(i => chooser(i).enabled), [true, true, false, true]);
        choose(1, 1);                                          // None, Repository, …
        compare(host.groupBy, ["status", "repo"]);
        compare(chooser(2).enabled, true);
        choose(2, 4);                                          // None, Organization, Reason, Relation, Type
        compare(host.groupBy, ["status", "repo", "type"]);
        choose(0, 2);                                          // Repository: level 2 loses it, Type moves up
        compare(host.groupBy, ["repo", "type"]);
        compare(texts(), ["Repository", "Type", "None", "Priority"]);
        compare(headerNames(), ["0 acme/api", "1 PRs", "0 acme/web", "1 Issues"]);
        choose(3, 2);
        compare(host.sortOrder, "oldest");
        compare(texts()[3], "Waiting longest");
        choose(0, 0);                                          // None clears the rest
        compare(host.groupBy, ["none"]);
        compare(texts(), ["None", "None", "None", "Waiting longest"]);
        compare(headerNames(), []);
        compare(list.count, 5);
        compare(panel.opened, true);
        compare(button.Accessible.description, "View: No grouping · Waiting longest");
    }

    function test_it301_escape_and_outside_click_close_only_the_panel() {
        openPanel();
        openChooser(0);
        keyClick(Qt.Key_Escape);
        tryCompare(chooser(0).popup, "visible", false);
        compare(panel.opened, true);
        keyClick(Qt.Key_Escape);
        tryCompare(panel, "visible", false);
        compare(host.closeRequests, 0);
        tryCompare(button, "activeFocus", true);
        openPanel();
        mouseClick(row(1), 20, row(1).height - 5);
        tryCompare(panel, "visible", false);
        compare(host.opened, []);
        compare(host.closeRequests, 0);
        // The popup closing takes the panel with it.
        openPanel();
        host.view.expanded = false;
        tryCompare(panel, "visible", false);
    }

    function test_it301_keyboard_and_minimum_width() {
        host.width = host.view.Layout.minimumWidth;
        button.forceActiveFocus();
        keyClick(Qt.Key_Space);
        tryCompare(panel, "opened", true);
        const at = panel.contentItem.mapToItem(null, 0, 0);
        verify(at.x >= panel.leftPadding);
        verify(at.x + panel.contentItem.width + panel.rightPadding <= host.width);
        const seen = [];
        for (let i = 0; i < 4; ++i) {
            seen.push([0, 1, 2, 3].filter(n => chooser(n).activeFocus)[0]);
            keyClick(Qt.Key_Tab);
        }
        compare(seen, [0, 1, 3, 0]);                           // level 3 is disabled
        keyClick(Qt.Key_Space);
        tryCompare(chooser(1).popup, "opened", true);
        keyClick(Qt.Key_Down);
        keyClick(Qt.Key_Return);
        compare(host.groupBy, ["status", "repo"]);
        compare(panel.opened, true);
    }

    function test_it302_headers_and_keyboard() {
        host.groupBy = ["status", "repo", "type"];
        tryVerify(() => list.count === 13 && row(12) !== null);
        compare(headerNames(), ["0 Needs me", "1 acme/api", "2 PRs", "0 Waiting on others",
                                "1 acme/api", "2 PRs", "1 acme/web", "2 Issues"]);
        compare(row(4).Accessible.name, "Waiting on others, 4 items, level 1, expanded");
        // Up and Down visit the items only.
        list.forceActiveFocus();
        const visited = [];
        for (let i = 0; i < 5; ++i) {
            keyClick(Qt.Key_Down);
            visited.push(list.currentIndex);
        }
        compare(visited, [3, 7, 8, 9, 12]);
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 12);
        keyClick(Qt.Key_Up);
        compare(list.currentIndex, 9);
        keyClick(Qt.Key_Return);
        compare(host.opened, ["W3"]);
        // Tab goes on to the next header; Space and Enter toggle it.
        keyClick(Qt.Key_Tab);
        verify(row(10).activeFocus);
        keyClick(Qt.Key_Backtab, Qt.ShiftModifier);
        verify(row(6).activeFocus);
        keyClick(Qt.Key_Space);
        compare(list.count, 10);
        compare(row(6).entry.collapsed, true);
        verify(row(6).activeFocus);
        keyClick(Qt.Key_Return);
        compare(list.count, 13);
        // Down continues from the header.
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 7);
        verify(!row(6).activeFocus);
        verify(row(7).highlighted);
        // Typing searches; the header counts follow.
        keyClick(Qt.Key_I);
        compare(host.searchText, "i");
    }

    function test_it302_tab_reaches_every_header() {
        const many = [];
        for (let i = 10; i < 40; ++i)
            many.push(it("P" + i, "waiting", "acme/r" + i));
        host.items = many;
        host.groupBy = ["repo"];
        tryCompare(list, "count", 60);
        list.forceActiveFocus();
        const seen = [];
        for (let i = 0; i < 30; ++i) {
            keyClick(Qt.Key_Tab);
            verify(list.focusedHeader);
            seen.push(list.focusedHeader.title);
        }
        compare(seen, many.map(i => i.repo));
        keyClick(Qt.Key_Tab);
        verify(!list.activeFocus);
    }

    // Rows are destroyed while one of them has the focus.
    function test_it303_changes_while_a_row_has_focus() {
        const groupings = [["repo", "status"], ["status"], ["type", "repo", "status"], ["none"], ["status", "type"]];
        for (const onHeader of [true, false]) {
            for (const groupBy of groupings) {
                list.forceActiveFocus();
                keyClick(Qt.Key_Down);
                if (onHeader)
                    keyClick(Qt.Key_Tab);
                host.groupBy = groupBy;
                tryVerify(() => row(0) !== null);
                list.forceActiveFocus();
                keyClick(onHeader ? Qt.Key_Tab : Qt.Key_Down);
                host.items = items(3).slice(1);                // the focused group or row goes away
                wait(20);
                host.items = [];
                wait(20);
                host.items = items(3);
                tryVerify(() => row(0) !== null);
            }
        }
        list.forceActiveFocus();
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 2);
    }

    function test_it302_all_collapsed_shows_no_placeholder() {
        mouseClick(row(2));
        mouseClick(row(0));
        compare(list.count, 2);
        tryVerify(() => headerNames().length === 2);
        compare(headerNames(), ["0 Needs me", "0 Waiting on others"]);
        compare(row(1).entry.visible, 4);
        compare(host.view.placeholderState, "");
        host.searchText = "nothing matches this";
        compare(host.view.placeholderState, "no_matches");
    }

    function test_it303_refresh_keeps_rows_scroll_and_current() {
        host.items = items(30);
        tryCompare(list, "count", 34);
        list.forceActiveFocus();
        for (let i = 0; i < 12; ++i)
            keyClick(Qt.Key_Down);
        const at = list.currentIndex;
        const before = row(at), above = row(at - 1), y = list.contentY;
        verify(y > 0);
        // One item changes, one goes away below.
        const next = items(30);
        next[at - 1] = Object.assign({}, next[at - 1], { title: "Renamed", changed: true });
        next.splice(25, 1);
        host.items = next;
        tryCompare(list, "count", 33);
        wait(400);                                             // remove transition
        compare(list.currentIndex, at);
        compare(list.contentY, y);
        verify(row(at) === before && row(at - 1) === above);
        compare(row(at + 1).item.title, "Renamed");
        // A new grouping starts at the top.
        host.groupBy = ["repo"];
        tryVerify(() => row(0) !== null && row(0).entry !== undefined);
        verify(list.contentY <= list.originY);
        compare(list.currentIndex, -1);
    }
}
