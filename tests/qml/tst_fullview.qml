import QtQuick
import QtTest

// IT-301–IT-303, IT-401–IT-403: the View panel, the grouped list, its rows and refreshes in the real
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
        host.width = host.viewMinimumWidth;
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

    // Opens the Filters menu with the mouse; with `withSubmenu` also its first submenu.
    function openFilters(withSubmenu) {
        const menu = findChild(host.view, "filterMenu");
        mouseClick(findChild(host.view, "filterButton"));
        tryCompare(menu, "opened", true);
        if (withSubmenu) {
            mouseClick(menu.itemAt(0));
            tryCompare(menu.itemAt(0).subMenu, "opened", true);
        }
        return menu;
    }

    function covers(menu, item, x, y) {
        const at = item.mapToItem(menu.contentItem, x, y);
        return menu.visible && at.x >= -menu.leftPadding && at.x < menu.width && at.y >= -menu.topPadding && at.y < menu.height;
    }

    function test_filters_outside_click_only_closes_data() {
        const out = [];
        for (const withSubmenu of [false, true]) {
            for (const target of ["row", "header", "refreshButton", "searchField", "viewButton", "filterButton"])
                out.push({ tag: target + (withSubmenu ? ", submenu open" : ""), target: target, withSubmenu: withSubmenu });
        }
        return out;
    }

    // The click that closes the menu reaches nothing under the pointer, and the
    // Filters button does not open the menu again.
    function test_filters_outside_click_only_closes(data) {
        host.items = items(8);
        tryVerify(() => row(10) !== null);
        list.forceActiveFocus();
        const count = list.count;
        const menu = openFilters(data.withSubmenu);
        const types = menu.itemAt(0).subMenu;
        const item = data.target === "row" ? row(8) : data.target === "header" ? row(2)
            : findChild(host.view, data.target);
        const x = data.target === "searchField" ? 5 : item.width / 4, y = item.height / 2;
        verify(!covers(menu, item, x, y) && !covers(types, item, x, y));
        mouseClick(item, x, y);
        tryCompare(menu, "visible", false);
        tryCompare(types, "visible", false);
        wait(50);
        compare(menu.visible, false);
        compare(panel.visible, false);
        compare(host.opened, []);
        compare(host.requests, []);
        compare(host.closeRequests, 0);
        compare(list.count, count);
        verify(findChild(host.view, "filterButton").activeFocus);
        // The next click works as usual.
        mouseClick(row(8), 20, 5);
        compare(host.opened, [row(8).item.id]);
    }

    function test_filters_escape_and_popup_close() {
        const menu = openFilters(true);
        const types = menu.itemAt(0).subMenu;
        keyClick(Qt.Key_Escape);
        tryCompare(types, "visible", false);
        compare(menu.opened, true);
        keyClick(Qt.Key_Escape);
        tryCompare(menu, "visible", false);
        compare(host.closeRequests, 0);
        tryCompare(findChild(host.view, "filterButton"), "activeFocus", true);
        // The popup closing takes the menu with it.
        openFilters(true);
        host.view.expanded = false;
        tryCompare(menu, "visible", false);
        tryCompare(types, "visible", false);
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

    // R1-01: when the selected row leaves, the selection is the next item, else the
    // previous one, else none; never a header, where Enter would do nothing.
    function test_it303_selection_moves_to_an_item() {
        const n1 = it("N1", "needs_me", "acme/api"), n2 = it("N2", "needs_me", "acme/api");
        const w1 = it("W1", "waiting", "acme/api"), w2 = it("W2", "waiting", "acme/api");
        host.items = [n1, n2, w1, w2];
        tryVerify(() => list.count === 6 && row(5) !== null);
        list.forceActiveFocus();
        keyClick(Qt.Key_Down);
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 2);                         // N2, the last of its group
        host.items = [n1, w1, w2];
        tryVerify(() => row(3) && row(3).highlighted);         // W1, past the next header
        compare(list.currentIndex, 3);
        keyClick(Qt.Key_Return);
        compare(host.opened, ["W1"]);
        keyClick(Qt.Key_Down);
        host.items = [n1];                                     // the whole group goes away
        tryVerify(() => row(1) && row(1).highlighted);
        keyClick(Qt.Key_Return);
        compare(host.opened, ["W1", "N1"]);
        host.items = [];
        wait(50);
        compare(list.currentIndex, -1);
    }

    function test_it303_selection_after_mouse_collapse() {
        list.forceActiveFocus();
        keyClick(Qt.Key_Down);                                 // N1
        mouseClick(row(0));
        tryVerify(() => row(2) && row(2).highlighted);         // W1
        compare(list.currentIndex, 2);
        keyClick(Qt.Key_Return);
        compare(host.opened, ["W1"]);
        mouseClick(row(1));                                    // nothing left to select
        wait(50);
        compare(list.count, 2);
        compare(list.currentIndex, -1);
    }

    function test_it303_emptied_list_fills_without_selection() {
        list.forceActiveFocus();
        keyClick(Qt.Key_Down);
        host.items = [];
        wait(50);
        host.items = items(3);
        tryVerify(() => row(0) !== null);
        wait(50);
        compare(list.currentIndex, -1);
        list.forceActiveFocus();
        keyClick(Qt.Key_Tab);
        verify(row(0).activeFocus);                            // the first header is not skipped
    }

    function test_it303_selection_moves_without_taking_focus() {
        list.forceActiveFocus();
        keyClick(Qt.Key_Down);                                 // N1
        verify(host.view.focusSearch(""));
        const search = host.activeFocusItem;
        host.items = items(3).slice(1);
        wait(50);
        compare(list.currentIndex, 1);                         // W1
        verify(host.activeFocusItem === search);
        // A header that has the focus keeps it, and no row becomes current.
        list.currentIndex = -1;
        list.forceActiveFocus();
        keyClick(Qt.Key_Tab);
        const header = row(0);
        verify(header.activeFocus);
        host.items = items(2).slice(1);
        wait(50);
        verify(row(0) === header && header.activeFocus);
        compare(list.currentIndex, -1);
        keyClick(Qt.Key_Space);
        wait(50);
        verify(header.activeFocus);
        compare(list.currentIndex, -1);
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

    function inView(index) {
        const slot = list.itemAtIndex(index);
        return slot !== null && slot.y >= list.contentY - 1 && slot.y + slot.height <= list.contentY + list.height + 1;
    }

    // R1-05: the selection moves on, but the list stays where the user scrolled to.
    function test_it303_selection_moves_without_scrolling() {
        host.items = items(30);
        tryCompare(list, "count", 34);
        list.forceActiveFocus();
        keyClick(Qt.Key_Down);                                 // N1, the only one of its group
        list.positionViewAtIndex(20, ListView.Beginning);
        wait(50);
        const top = row(20), y = top.mapToItem(null, 0, 0).y;
        compare(top.item.id, "W18");
        host.items = items(30).slice(1);
        wait(400);                                             // remove transition, or a scroll
        compare(list.currentIndex, 1);                         // W1
        verify(row(18) === top);
        compare(top.mapToItem(null, 0, 0).y, y);
        // The arrow keys bring the selected row into view, from there and all the way.
        verify(!inView(1));
        for (const key of [Qt.Key_Down, Qt.Key_Up]) {
            for (let i = 0; i < 28; ++i) {
                const before = list.currentIndex;
                keyClick(key);
                compare(list.currentIndex, before + (key === Qt.Key_Down ? 1 : -1));
                verify(inView(list.currentIndex), "row " + list.currentIndex + " is out of view");
                verify(row(list.currentIndex).highlighted);
            }
        }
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

    // Left edge (right edge when mirrored) of a named part of a row, in the window.
    function edge(item, name) {
        const part = findChild(item, name);
        verify(part, name);
        return part.mapToItem(null, host.mirrored ? part.width : 0, 0).x;
    }

    // Waits for the rows of a grouping: `headers` of them on top, then an item.
    function group(groupBy, headers) {
        host.groupBy = groupBy;
        tryVerify(() => row(headers) !== null && row(headers).item !== undefined);
        waitForRendering(host.view);
        return row(headers);
    }

    function test_it401_titles_line_up_data() {
        return [{ tag: "left to right" }, { tag: "right to left", mirrored: true },
                { tag: "minimum width", minimum: true }, { tag: "minimum width, right to left", minimum: true, mirrored: true }];
    }

    function test_it401_titles_line_up(data) {
        host.mirrored = data.mirrored === true;
        host.items = items(1);                                 // no scroll bar: on Plasma 5 it narrows the rows
        if (data.minimum)
            host.width = host.viewMinimumWidth;
        const plain = group(["none"], 0);
        const title = edge(plain, "title"), trailing = edge(plain, "trailing"), width = plain.width;
        const steps = [];
        for (const groupBy of [["status"], ["owner", "repo"], ["status", "repo", "type"]]) {
            const levels = groupBy.length;
            const item = group(groupBy, levels);
            compare(edge(item, "title"), edge(row(levels - 1), "name"), groupBy.join());
            compare(edge(item, "trailing"), trailing);
            compare(item.width, width);
            steps.push(Math.abs(edge(item, "title") - title));
        }
        compare(steps[0], 0);
        verify(steps[1] > 0);
        compare(steps[2], steps[1] * 2);
    }

    function test_it402_type_icon() {
        const merged = Object.assign(it("M1", "needs_me", "acme/api"), { state: "MERGED" });
        const closed = Object.assign(it("C1", "needs_me", "acme/api"), { state: "CLOSED" });
        host.items = [it("N1", "needs_me", "acme/api"), merged, closed];
        const icons = () => [1, 2, 3].map(i => findChild(row(i), "typeIcon").opacity);
        const title = edge(group(["status"], 1), "title");
        tryVerify(() => row(3) !== null);
        compare(icons(), [1, 1, 1]);
        compare(edge(group(["type"], 1), "title"), title);
        tryVerify(() => row(3) !== null);
        compare(icons(), [0, 1, 1]);
        compare(edge(row(2), "title"), title);
    }

    function test_it403_nothing_is_lost() {
        host.items = [Object.assign(it("N1", "needs_me", "acme/api"), { number: 41, relations: ["review_requested"],
                          reasons: [{ code: "review_requested" }, { code: "ci_failing" }] })];
        const cases = [{ by: ["none"], number: "acme/api#41", chips: ["Review requested", "CI failing"] },
                       { by: ["owner"], number: "api#41", chips: ["Review requested", "CI failing"] },
                       { by: ["reason"], number: "acme/api#41", chips: ["CI failing"] },
                       { by: ["owner", "repo", "relation"], number: "#41", chips: ["CI failing"] }];
        for (const c of cases) {
            const item = group(c.by, c.by[0] === "none" ? 0 : c.by.length);
            compare(item.numberText, c.number);
            compare(item.visibleChips.map(chip => chip.text), c.chips);
            compare(item.Accessible.name, "acme/api#41, Title N1, Review requested, CI failing");
            compare(item.toolTipText.split("\n")[0], "acme/api#41");
            verify(item.toolTipText.indexOf("Review requested, CI failing") > 0);
        }
        compare(row(1).title, "api");
        compare(row(1).Accessible.name, "acme/api, 1 item, level 2, expanded");
        // An existing row follows the grouping too.
        const item = row(3);
        const number = findChild(item, "number");
        verify(number.visible);
        item.groupBy = "owner";
        compare(item.numberText, "api#41");
        verify(!number.visible);
        compare(item.visibleChips.length, 2);
    }

    // The bare number stands on the chips line, also when there are no chips.
    function test_number_without_chips() {
        host.items = [Object.assign(it("N1", "needs_me", "acme/api"), { reasons: [] })];
        const item = group(["repo"], 1);
        const number = findChild(item, "number");
        verify(number.visible && number.height > 0);
        verify(number.mapToItem(item, 0, 0).y > findChild(item, "title").mapToItem(item, 0, 0).y);
    }
}
