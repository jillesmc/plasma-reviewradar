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
        return Filters.sorted(sortable(), order).map(i => i.id);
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
}
