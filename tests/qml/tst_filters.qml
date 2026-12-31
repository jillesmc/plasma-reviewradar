import QtQuick
import QtTest

import "../../contents/ui/filters.js" as Filters

// UT-060–UT-063: view filters and text search over snapshot items (ADR-003).
TestCase {
    name: "Filters"

    function it(id, kind, section, repo, extra) {
        const item = {
            id: id, kind: kind, section: section, repo: repo, number: 1, title: "Title " + id,
            author: "octocat", relations: ["authored"], reasons: [{ code: "open" }], changed: false
        };
        for (const key in (extra || {}))
            item[key] = extra[key];
        return item;
    }

    // 3 PRs and 2 issues.
    function mixed() {
        return [
            it("PR_1", "pr", "needs_me", "acme/api", { reasons: [{ code: "review_requested" }], relations: ["review_requested"] }),
            it("PR_2", "pr", "changed", "acme/api", { changed: true }),
            it("PR_3", "pr", "waiting", "acme/cli"),
            it("I_1", "issue", "waiting", "acme/web"),
            it("I_2", "issue", "waiting", "acme/infra", { relations: ["assigned"] })
        ];
    }

    // 2 needs me, 1 changed, 6 waiting.
    function nine() {
        const out = [it("N1", "pr", "needs_me", "acme/api"), it("N2", "pr", "needs_me", "acme/api"),
                     it("C1", "pr", "changed", "acme/api", { changed: true })];
        for (let i = 0; i < 6; ++i)
            out.push(it("W" + i, "pr", "waiting", "acme/api"));
        return out;
    }

    function test_ut060_type_filter() {
        const r = Filters.apply(mixed(), { types: ["issue"] }, "");
        compare(r.visible.length, 2);
        compare(r.hidden, 3);
        compare(r.total, 5);
        compare(r.visible.map(i => i.id), ["I_1", "I_2"]);
        compare(r.hiddenIds, ["PR_1", "PR_2", "PR_3"]);
    }

    function test_ut061_section_counts() {
        const r = Filters.apply(nine(), { sections: ["needs_me"] }, "");
        compare(r.sections.needs_me, { visible: 2, total: 2 });
        compare(r.sections.changed, { visible: 0, total: 1 });
        compare(r.sections.waiting, { visible: 0, total: 6 });
        compare(r.anyChanged, 0);
        compare(Filters.apply(nine(), {}, "").anyChanged, 1);
    }

    function test_ut062_owner_filter_hides_nothing() {
        const filters = { repos: ["acme"] };
        const r = Filters.apply(mixed(), filters, "");
        compare(r.hidden, 0);
        compare(r.visible.length, 5);
        verify(Filters.isActive(filters));
        verify(!Filters.isActive({ types: [], repos: [] }));
        compare(Filters.apply(mixed(), { repos: ["acme/web"] }, "").visible.map(i => i.id), ["I_1"]);
        compare(Filters.apply(mixed(), { repos: ["ACME/API"] }, "").visible.length, 2);
        compare(Filters.apply(mixed(), { repos: ["acmeco"] }, "").visible.length, 0);
    }

    function test_ut063_search() {
        const items = [
            it("PR_41", "pr", "needs_me", "acme/api", { number: 41, title: "Add retry to uploader", author: "alice" }),
            it("PR_9", "pr", "waiting", "octocat/dotfiles", { number: 9, title: "Bump nvim config", author: "octocat" })
        ];
        compare(Filters.apply(items, {}, "RETRY").visible.map(i => i.id), ["PR_41"]);
        compare(Filters.apply(items, {}, "#41").visible.map(i => i.id), ["PR_41"]);
        compare(Filters.apply(items, {}, "alice").visible.map(i => i.id), ["PR_41"]);
        compare(Filters.apply(items, {}, "dotfiles#9").visible.map(i => i.id), ["PR_9"]);
        compare(Filters.apply(items, {}, "  ").visible.length, 2);
        // search narrows the list and the --except ids, but not the filter banner count
        const r = Filters.apply(items, {}, "retry");
        compare(r.hidden, 0);
        compare(r.hiddenIds, ["PR_9"]);
    }

    function test_groups_and_or() {
        // OR inside a group, AND across groups
        const r = Filters.apply(mixed(), { relations: ["review_requested", "assigned"], types: ["pr"] }, "");
        compare(r.visible.map(i => i.id), ["PR_1"]);
        compare(Filters.apply(mixed(), { reasons: ["review_requested"] }, "").visible.map(i => i.id), ["PR_1"]);
    }

    // UT-501: the star is one more condition of the list.
    function test_ut501_favorites() {
        const list = (filters, search, favorites) => Filters.apply(mixed(), filters, search, "priority", ["status"], [], favorites);
        const star = list({}, "", ["ACME/api", "acme/web"]);
        compare(star.visible.map(i => i.id), ["PR_1", "PR_2", "I_1"]);
        compare(star.hidden, 2);
        compare(star.hiddenIds, ["PR_3", "I_2"]);
        compare(star.total, 5);
        compare(star.anyChanged, 1);
        // With filters: both must pass; I_2 fails both and counts once.
        const both = list({ types: ["pr"] }, "", ["acme/api", "acme/web"]);
        compare(both.visible.map(i => i.id), ["PR_1", "PR_2"]);
        compare(both.hidden, 3);
        compare(both.hiddenIds, ["PR_3", "I_1", "I_2"]);
        // With the search too, whose items are in hiddenIds only.
        const all = list({ types: ["pr"] }, "PR_2", ["acme/api"]);
        compare(all.visible.map(i => i.id), ["PR_2"]);
        compare(all.hidden, 3);
        compare(all.hiddenIds, ["PR_1", "PR_3", "I_1", "I_2"]);
        for (const off of [[], undefined, null, ["acme"]]) {
            compare(list({}, "", off).hidden, 0);
            compare(list({}, "", off).visible.length, 5);
        }
        compare(list({}, "", ["other/repo"]).entries, []);
        compare([[{}, false], [{}, true], [{ types: ["pr"] }, false], [{ types: ["pr"] }, true]]
                .map(c => Filters.hiddenCause(c[0], c[1])), ["", "favorites", "filters", "both"]);
    }

    function test_ut502_normalize_favorites() {
        compare(Filters.normalizeFavorites(["acme/api", "acme", "acme/", "a/b/c", "", "  ", "ACME/Api", " acme/web ", "/x",
                                            "a b/c", "octo-org/dot.files_1"]),
                ["acme/api", "acme/web", "octo-org/dot.files_1"]);
        compare(Filters.normalizeFavorites("acme/api, acme/web"), ["acme/api", "acme/web"]);
        for (const none of [null, undefined, "", []])
            compare(Filters.normalizeFavorites(none), []);
        verify(Filters.isFavorite("ACME/api", ["acme/API"]));
        verify(!Filters.isFavorite("acme/api2", ["acme/api"]));
        verify(!Filters.isFavorite("acme/api", null));
    }

    function test_ut503_toggle_favorite() {
        const list = ["acme/api"];
        compare(Filters.toggleFavorite(list, "acme/web"), ["acme/api", "acme/web"]);
        compare(Filters.toggleFavorite(list, "ACME/API"), []);
        compare(Filters.toggleFavorite(null, "acme/api"), ["acme/api"]);
        compare(Filters.toggleFavorite(["acme/api", "acme/web"], "Acme/Api"), ["acme/web"]);
        compare(Filters.toggleFavorite(list, "acme"), ["acme/api"]);
        compare(list, ["acme/api"]);
    }

    // IT-507, the rule: what the settings page keeps when the stored list changes.
    function test_it507_merge_favorites() {
        const merge = Filters.mergeFavorites;
        compare(merge(["a/a", "b/new"], ["a/a"], ["a/a", "c/popup"]), ["a/a", "b/new", "c/popup"]);
        compare(merge([], ["a/a"], ["a/a", "c/popup"]), ["c/popup"]);                // a/a was removed here
        compare(merge(["a/a", "b/new"], ["a/a"], []), ["b/new"]);                    // and there
        compare(merge(["a/a", "b/new"], ["a/a"], ["a/a", "B/NEW"]), ["a/a", "b/new"]); // both added it
        compare(merge(["a/a", "b/new"], ["a/a"], ["a/a", "b/new"]), ["a/a", "b/new"]); // its own Apply
        compare(merge([], ["a/a"], []), []);
        compare(merge(null, null, ["a/a"]), ["a/a"]);
    }

    function test_from_config_and_toggle() {
        const f = Filters.fromConfig({ filterTypes: ["issue"], filterRepos: ["acme", "", "acme"] });
        compare(f.types, ["issue"]);
        compare(f.repos, ["acme"]);
        compare(f.sections, []);
        const list = ["pr"];
        compare(Filters.toggled(list, "issue"), ["pr", "issue"]);
        compare(Filters.toggled(list, "pr"), []);
        compare(list, ["pr"]);
    }

    function test_menu_options_with_stale_values() {
        const repos = Filters.repoOptions(mixed(), ["old/repo", "acme"]);
        compare(repos.map(o => o.value), ["acme", "acme/api", "acme/cli", "acme/infra", "acme/web", "old/repo"]);
        compare(repos[repos.length - 1].present, false);
        compare(repos[0].present, true);
        const reasons = Filters.reasonOptions(mixed(), ["ci_failing"]);
        compare(reasons, [{ value: "review_requested", present: true }, { value: "open", present: true },
                          { value: "ci_failing", present: false }]);
    }

    // UT-123: sort inside each section; sections stay Needs me → Changed → Waiting.
    // Snapshot order (priority) is N2, N1 | C1 | W1, W2, W3, W4.
    function sortable() {
        return [
            it("N2", "pr", "needs_me", "acme/web", { updatedAt: "2026-12-23T10:00:00Z", createdAt: "2026-12-01T09:00:00Z", number: 2 }),
            it("N1", "pr", "needs_me", "Acme/api", { updatedAt: "2026-12-23T12:00:00Z", createdAt: "2026-12-10T09:00:00Z", number: 1 }),
            it("C1", "pr", "changed", "zeta/x", { updatedAt: "2026-12-23T09:00:00Z", createdAt: "2026-12-20T09:00:00Z", number: 9 }),
            it("W1", "pr", "waiting", "acme/cli", { updatedAt: "2026-12-23T08:00:00Z", createdAt: "2026-12-05T09:00:00Z", number: 5 }),
            it("W2", "issue", "waiting", "acme/api", { updatedAt: "2026-12-23T11:00:00Z", createdAt: "2026-12-05T09:00:00Z", number: 7 }),
            it("W3", "pr", "waiting", "ACME/cli", { updatedAt: "2026-12-23T13:00:00Z", createdAt: null, number: 3 }),
            it("W4", "pr", "waiting", "acme/api", { updatedAt: "", createdAt: "2026-12-22T09:00:00Z", number: 4 })
        ];
    }

    function ids(order) {
        return Filters.apply(sortable(), {}, "", order).visible.map(i => i.id);
    }

    function test_ut123_sort_orders() {
        compare(ids("priority"), ["N2", "N1", "C1", "W1", "W2", "W3", "W4"]);
        compare(ids("recent"), ["N1", "N2", "C1", "W3", "W2", "W1", "W4"]);     // missing time last
        compare(ids("oldest"), ["N2", "N1", "C1", "W1", "W2", "W3", "W4"]);     // missing time last
        compare(ids("repo"), ["N1", "N2", "C1", "W2", "W4", "W3", "W1"]);       // case-insensitive, then recent
        compare(ids("created"), ["N1", "N2", "C1", "W4", "W2", "W1", "W3"]);    // tie 12-05 -> number 7 before 5
    }

    function test_sort_fallback_and_apply() {
        compare(Filters.normalizeSort("bogus"), "priority");
        compare(Filters.normalizeSort(undefined), "priority");
        compare(Filters.normalizeSort("repo"), "repo");
        compare(ids("bogus"), ids("priority"));
        compare(Filters.SORT_ORDERS, ["priority", "recent", "oldest", "repo", "created"]);
        // apply() sorts the visible list and leaves the input untouched
        const items = sortable();
        const r = Filters.apply(items, { types: ["pr"] }, "", "recent");
        compare(r.visible.map(i => i.id), ["N1", "N2", "C1", "W3", "W1", "W4"]);
        compare(r.hiddenIds, ["W2"]);
        compare(items[0].id, "N2");
        compare(Filters.apply(items, {}, "").visible.map(i => i.id), ids("priority"));
    }

    // ------------------------------------------------------------ grouping

    // One line per entry: "0 needs_me 1/2", "1 acme/api 1 [collapsed]" or the item id.
    function outline(result) {
        return result.entries.map(e => e.type === "item" ? e.item.id
            : e.level + " " + e.value + " " + (e.visible === e.total ? e.total : e.visible + "/" + e.total)
              + (e.collapsed ? " [collapsed]" : ""));
    }

    function grouped(items, groupBy, collapsed, sort) {
        return Filters.apply(items, {}, "", sort || "priority", groupBy, collapsed);
    }

    function keyOf(result, level, value) {
        return result.entries.filter(e => e.type === "header" && e.level === level && e.value === value)[0].key;
    }

    function test_ut301_default_grouping_is_todays_list_data() {
        return [
            { tag: "priority", ids: ["N2", "N1", "C1", "W1", "W2", "W3", "W4"] },
            { tag: "recent", ids: ["N1", "N2", "C1", "W3", "W2", "W1", "W4"] },
            { tag: "oldest", ids: ["N2", "N1", "C1", "W1", "W2", "W3", "W4"] },
            { tag: "repo", ids: ["N1", "N2", "C1", "W2", "W4", "W3", "W1"] },
            { tag: "created", ids: ["N1", "N2", "C1", "W4", "W2", "W1", "W3"] }
        ];
    }

    function test_ut301_default_grouping_is_todays_list(row) {
        const r = Filters.apply(sortable(), {}, "", row.tag);
        const o = row.ids;
        compare(outline(r), ["0 needs_me 2", o[0], o[1], "0 changed 1", o[2], "0 waiting 4", o[3], o[4], o[5], o[6]]);
        compare(r.visible.map(i => i.id), o);
        compare(outline(grouped(sortable(), ["status"], [], row.tag)), outline(r));
        // the other fixtures: same rows as the `visible` list, one header per section with items
        [mixed(), nine()].forEach(items => {
            const other = Filters.apply(items, {}, "", row.tag);
            compare(other.entries.filter(e => e.type === "item").map(e => e.key), other.visible.map(i => i.id));
            other.entries.filter(e => e.type === "header").forEach(e =>
                compare({ visible: e.visible, total: e.total }, other.sections[e.value]));
        });
    }

    function test_ut301_no_grouping() {
        // the sort order alone, across sections; priority is the snapshot order
        compare(outline(grouped(sortable(), ["none"], [], "recent")), ["W3", "N1", "W2", "N2", "C1", "W1", "W4"]);
        const reversed = sortable().reverse();
        compare(outline(grouped(reversed, ["none"])), reversed.map(i => i.id));
        compare(grouped([], ["none"]).entries, []);
        compare(Filters.apply(null, {}, "").entries, []);
    }

    function test_ut302_entry_shape() {
        const item = it("N1", "pr", "needs_me", "acme/api");
        compare(grouped([item], ["status"]).entries, [
            { type: "header", key: "status:needs_me", level: 0, dimension: "status", value: "needs_me",
              visible: 1, total: 1, collapsed: false },
            { type: "item", key: "N1", item: item }
        ]);
    }

    function test_ut302_dimensions_data() {
        return [
            { tag: "status", groups: ["0 needs_me 1", "0 changed 1", "0 waiting 4"] },
            { tag: "repo", groups: ["0 Zeta/app 1", "0 acme/api 3", "0 acme/cli 1", "0 beta 1"] },
            { tag: "owner", groups: ["0 Zeta 1", "0 acme 4", "0 beta 1"] },
            { tag: "reason", groups: ["0 ci_failing 1", "0 new_comment 1", "0 open 1", "0 a_new_code 1", "0 z_new_code 1", "0  1"] },
            { tag: "relation", groups: ["0 review_requested 1", "0 team_requested 1", "0 assigned 1", "0 authored 1", "0 reviewed 1", "0  1"] },
            { tag: "type", groups: ["0 pr 4", "0 issue 2"] }
        ];
    }

    function test_ut302_dimensions(row) {
        const items = [
            it("1", "issue", "waiting", "acme/api", { reasons: [], relations: [] }),
            it("2", "pr", "waiting", "ACME/api", { reasons: [{ code: "z_new_code" }], relations: ["reviewed"] }),
            it("3", "pr", "changed", "acme/cli", { reasons: [{ code: "a_new_code" }], relations: ["authored", "reviewed"] }),
            // main value: the first reason, and the first relation in relation order
            it("4", "pr", "needs_me", "Zeta/app", { reasons: [{ code: "ci_failing" }, { code: "open" }], relations: ["authored", "review_requested"] }),
            it("5", "issue", "waiting", "Acme/API", { reasons: [{ code: "open" }], relations: ["authored", "assigned"] }),
            it("6", "pr", "waiting", "beta", { reasons: [{ code: "new_comment", login: "alice" }], relations: ["authored", "team_requested"] })
        ];
        const r = grouped(items, [row.tag]);
        compare(outline(r).filter(line => line.indexOf("0 ") === 0), row.groups);
        compare(r.entries.filter(e => e.type === "item").map(e => e.key).sort(), ["1", "2", "3", "4", "5", "6"]);
    }

    // The content of an item moves in one header step per level after the first.
    function test_item_indent() {
        compare(["none", "status", "status,repo", "status,repo,type"].map(g => Filters.itemIndent(g)), [0, 0, 1, 2]);
    }

    function test_ut302_missing_fields_and_odd_names() {
        const r = grouped([{ id: "x" }, it("y", "pr", "waiting", "constructor/__proto__")], ["repo", "reason", "relation"]);
        compare(outline(r), ["0 constructor/__proto__ 1", "1 open 1", "2 authored 1", "y", "0  1", "1  1", "2  1", "x"]);
    }

    // zeta/x has the only listed needs-me item.
    function repos() {
        return [
            it("N", "pr", "needs_me", "zeta/x"), it("C", "pr", "changed", "acme/web"),
            it("W1", "issue", "waiting", "beta/b"), it("W2", "pr", "waiting", "acme/api"), it("W3", "issue", "waiting", "zeta/x")
        ];
    }

    function headers(result, level) {
        return result.entries.filter(e => e.type === "header" && e.level === level).map(e => e.value);
    }

    function test_ut303_needs_me_groups_first() {
        compare(headers(grouped(repos(), ["repo"]), 0), ["zeta/x", "acme/api", "acme/web", "beta/b"]);
        compare(headers(grouped(repos(), ["owner"]), 0), ["zeta", "acme", "beta"]);
        // inside a status every sibling is alike: A–Z
        compare(headers(grouped(repos(), ["status", "repo"]), 1), ["zeta/x", "acme/web", "acme/api", "beta/b", "zeta/x"]);
        // inside its parent: zeta/x needs me as a PR only
        compare(outline(grouped(repos(), ["type", "repo"])),
                ["0 pr 3", "1 zeta/x 1", "N", "1 acme/api 1", "W2", "1 acme/web 1", "C",
                 "0 issue 2", "1 beta/b 1", "W1", "1 zeta/x 1", "W3"]);
        // only listed items count
        compare(headers(Filters.apply(repos(), { sections: ["changed", "waiting"] }, "", "", ["repo"]), 0),
                ["acme/api", "acme/web", "beta/b", "zeta/x"]);
        compare(headers(Filters.apply(repos(), { types: ["issue"] }, "", "", ["owner"]), 0), ["beta", "zeta"]);
    }

    // 260 items over every status, 7 repos of 3 owners and both types.
    function many() {
        const out = [];
        for (let i = 0; i < 260; ++i)
            out.push(it("M" + i, i % 3 ? "pr" : "issue", ["needs_me", "changed", "waiting"][i % 5 % 3], "own" + i % 7 % 3 + "/r" + i % 7));
        return out;
    }

    function test_ut304_three_levels() {
        const r = grouped(many(), ["owner", "status", "type"]);
        const items = r.entries.filter(e => e.type === "item").map(e => e.key);
        compare(items.length, 260);
        compare(items.slice().sort(), many().map(i => i.id).sort());
        const keys = r.entries.map(e => e.key);
        compare(keys.filter((k, i) => keys.indexOf(k) === i).length, keys.length);
        // pre-order: every entry sits in the open header one level up, and each header's
        // direct children add up to its count
        const open = [];
        let checked = 0;
        const close = depth => {
            while (open.length > depth) {
                const done = open.pop();
                compare(done.children, done.header.total);
                compare(done.header.visible, done.header.total);
                ++checked;
            }
        };
        r.entries.forEach(e => {
            const depth = e.type === "item" ? 3 : e.level;
            close(depth);
            compare(open.length, depth);
            if (depth > 0)
                open[depth - 1].children += e.type === "item" ? 1 : e.total;
            if (e.type === "header") {
                compare(e.dimension, ["owner", "status", "type"][e.level]);
                open.push({ header: e, children: 0 });
            }
        });
        close(0);
        compare(checked, r.entries.length - 260);
    }

    function test_ut305_counts_per_path() {
        // the PR filter hides I_1 and I_2: their repos have no listed item left
        compare(outline(Filters.apply(mixed(), { types: ["pr"] }, "", "", ["status", "repo"])),
                ["0 needs_me 1", "1 acme/api 1", "PR_1", "0 changed 1", "1 acme/api 1", "PR_2",
                 "0 waiting 1/3", "1 acme/cli 1", "PR_3"]);
        compare(outline(Filters.apply(mixed(), {}, "PR_1", "", ["repo", "status"])),
                ["0 acme/api 1/2", "1 needs_me 1", "PR_1"]);
        compare(outline(Filters.apply(mixed(), { types: ["pr"] }, "PR_3", "", ["owner"])), ["0 acme 1/5", "PR_3"]);
        compare(Filters.apply(mixed(), {}, "no such text", "", ["repo"]).entries, []);
    }

    function test_ut306_collapse_removes_the_subtree() {
        const groupBy = ["repo", "status"];
        const items = repos();
        const all = grouped(items, groupBy);
        compare(outline(all), ["0 zeta/x 2", "1 needs_me 1", "N", "1 waiting 1", "W3", "0 acme/api 1", "1 waiting 1", "W2",
                               "0 acme/web 1", "1 changed 1", "C", "0 beta/b 1", "1 waiting 1", "W1"]);
        const parent = keyOf(all, 0, "zeta/x");
        const child = keyOf(all, 1, "needs_me");
        // order, counts and the other groups stay
        const noParent = grouped(items, groupBy, [parent]);
        compare(outline(noParent), ["0 zeta/x 2 [collapsed]"].concat(outline(all).slice(5)));
        const noChild = grouped(items, groupBy, [child]);
        compare(outline(noChild), ["0 zeta/x 2", "1 needs_me 1 [collapsed]"].concat(outline(all).slice(3)));
        compare(outline(grouped(items, groupBy, [child, parent])), outline(noParent));
        [noParent, noChild].forEach(r => {
            compare(r.visible, all.visible);
            compare(r.hiddenIds, all.hiddenIds);
            compare(r.sections, all.sections);
        });
        // every group collapsed: the headers remain
        const none = grouped(items, groupBy, all.entries.filter(e => e.level === 0).map(e => e.key));
        compare(none.entries.map(e => e.type), ["header", "header", "header", "header"]);
        compare(none.visible.length, 5);
    }

    function test_ut307_normalize_group_by_data() {
        return [
            { tag: "valid", value: ["repo", "status"], out: ["repo", "status"] },
            { tag: "unknown", value: ["bogus", "repo", "Status"], out: ["repo"] },
            { tag: "repeated", value: ["repo", "repo", "type", "repo"], out: ["repo", "type"] },
            { tag: "more than three", value: ["type", "bogus", "owner", "repo", "status"], out: ["type", "owner", "repo"] },
            { tag: "empty list", value: [], out: ["status"] },
            { tag: "empty text", value: "", out: ["status"] },
            { tag: "unset", value: undefined, out: ["status"] },
            { tag: "nothing valid", value: ["bogus", ""], out: ["status"] },
            { tag: "none", value: ["none"], out: ["none"] },
            { tag: "none with junk", value: ["bogus", "none"], out: ["none"] },
            { tag: "none with a dimension", value: ["none", "repo"], out: ["repo"] },
            { tag: "spaces", value: "repo, status ,type", out: ["repo", "status", "type"] }
        ];
    }

    function test_ut307_normalize_group_by(row) {
        compare(Filters.normalizeGroupBy(row.value), row.out);
        compare(Filters.normalizeGroupBy(row.out), row.out);
    }

    function test_ut308_level_editing() {
        const three = ["status", "repo", "type"];
        // choose
        compare(Filters.setGroupLevel(["status"], 1, "repo"), ["status", "repo"]);
        compare(Filters.setGroupLevel(["none"], 0, "owner"), ["owner"]);
        compare(Filters.setGroupLevel(three, 1, "reason"), ["status", "reason", "type"]);
        compare(Filters.setGroupLevel(three, 1, "repo"), three);
        // a dimension of a later level moves here and the rest moves up
        compare(Filters.setGroupLevel(three, 0, "repo"), ["repo", "type"]);
        compare(Filters.setGroupLevel(three, 0, "type"), ["type", "repo"]);
        compare(Filters.setGroupLevel(three, 1, "type"), ["status", "type"]);
        // none clears the later levels too
        compare(Filters.setGroupLevel(three, 1, "none"), ["status"]);
        compare(Filters.setGroupLevel(three, 0, "none"), ["none"]);
        // not offered: used by an earlier level, disabled level, unknown value or level
        compare(Filters.setGroupLevel(three, 1, "status"), three);
        compare(Filters.setGroupLevel(["none"], 1, "repo"), ["none"]);
        compare(Filters.setGroupLevel(["status"], 2, "repo"), ["status"]);
        compare(Filters.setGroupLevel(three, 0, "bogus"), three);
        compare(Filters.setGroupLevel(three, 3, "owner"), three);
        compare(three, ["status", "repo", "type"]);
    }

    function test_ut308_level_choosers() {
        const levels = Filters.groupLevels(["repo", "status"]);
        compare(levels.map(l => l.value), ["repo", "status", "none"]);
        compare(levels.map(l => l.enabled), [true, true, true]);
        compare(levels[0].options, ["none", "status", "repo", "owner", "reason", "relation", "type"]);
        compare(levels[1].options, ["none", "status", "owner", "reason", "relation", "type"]);
        compare(levels[2].options, ["none", "owner", "reason", "relation", "type"]);
        compare(Filters.groupLevels(["none"]).map(l => l.enabled), [true, false, false]);
        compare(Filters.groupLevels(["type"]).map(l => l.enabled), [true, true, false]);
    }

    function test_ut309_collapse_keys() {
        // one state per grouping
        const byStatus = grouped(repos(), ["status"]);
        const nested = grouped(repos(), ["status", "repo"]);
        const key = keyOf(byStatus, 0, "waiting");
        verify(key !== keyOf(nested, 0, "waiting"));
        compare(outline(grouped(repos(), ["status", "repo"], [key])), outline(nested));
        compare(keyOf(byStatus, 0, "waiting"), Filters.groupKey(["status"], ["waiting"]));
        compare(keyOf(nested, 1, "beta/b"), Filters.groupKey(["status", "repo"], ["waiting", "beta/b"]));
        // values with separators, commas, escapes and non-ASCII text do not collide
        const paths = [["a/b", "c"], ["a", "b/c"], ["a", "b", "c"], ["a,b", "c"], ["a:b", "c"], ["a%002fb", "c"],
                       ["", "a"], ["a", ""], ["a"], ["á", "c"], ["\ud800", "c"]];
        const keys = paths.map(p => Filters.groupKey(["reason", "repo", "type"], p));
        compare(keys.filter((k, i) => keys.indexOf(k) === i).length, paths.length);
        keys.forEach(k => verify(/^[A-Za-z0-9_.%\/:-]+$/.test(k), k));
        // the spelling of a repo does not change its key
        compare(keyOf(grouped([it("1", "pr", "waiting", "ACME/Api")], ["repo"]), 0, "ACME/Api"), Filters.groupKey(["repo"], ["acme/api"]));
    }

    function test_ut309_toggle_and_cap() {
        const list = ["repo:a", "repo:b"];
        compare(Filters.toggleCollapsed(list, "repo:c"), ["repo:a", "repo:b", "repo:c"]);
        compare(Filters.toggleCollapsed(list, "repo:a"), ["repo:b"]);
        compare(Filters.toggleCollapsed(undefined, "repo:a"), ["repo:a"]);
        compare(list, ["repo:a", "repo:b"]);
        const full = [];
        for (let i = 0; i < 200; ++i)
            full.push("repo:r" + i);
        const next = Filters.toggleCollapsed(full, "repo:new");
        compare(next.length, 200);
        compare([next[0], next[199]], ["repo:r1", "repo:new"]);
        compare(Filters.toggleCollapsed(full, "repo:r5").length, 199);
        // a hand-edited value: repeated, blank and too many
        compare(Filters.normalizeCollapsed(["x", "x", " "].concat(full)).length, 200);
    }

    function test_ut309_legacy_import() {
        const first = Filters.importCollapsedSections([], ["waiting", "bogus", "needs_me"]);
        compare(first.collapsedSections, []);
        compare(outline(grouped(repos(), ["status"], first.collapsedGroups)),
                ["0 needs_me 1 [collapsed]", "0 changed 1", "C", "0 waiting 3 [collapsed]"]);
        // only once: the cleared key imports nothing, also after the user expanded a group
        compare(Filters.importCollapsedSections(first.collapsedGroups, first.collapsedSections), null);
        compare(Filters.importCollapsedSections([], undefined), null);
        // earlier entries stay and nothing is added twice
        const again = Filters.importCollapsedSections(["repo:a"].concat(first.collapsedGroups), ["waiting"]);
        compare(again.collapsedGroups, ["repo:a"].concat(first.collapsedGroups));
        // only unknown names: still cleared
        compare(Filters.importCollapsedSections([], ["bogus"]), { collapsedGroups: [], collapsedSections: [] });
    }
}
