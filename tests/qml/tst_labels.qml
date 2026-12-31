import QtQuick
import QtTest

import "../../contents/ui/labels.js" as Labels

// UT-105: labels.js turns backend codes into English text through i18n/i18np.
// No KLocalizedContext here, so labels.js uses its %1-substitution fallback.
TestCase {
    name: "Labels"

    function test_reason_text() {
        compare(Labels.reasonText({ code: "new_comment", login: "alice" }), "New comment by @alice");
        compare(Labels.reasonText({ code: "review_requested" }), "Review requested");
        compare(Labels.reasonText({ code: "team_review", team: "acme/platform" }), "Team review: @acme/platform");
        compare(Labels.reasonText({ code: "checking_mergeable" }), "Checking mergeability");
    }

    function test_change_text() {
        compare(Labels.changeText({ code: "checks", from: "running", to: "failing" }), "CI: running → failing");
        compare(Labels.changeText({ code: "review", login: "bob" }), "New review by @bob");
        compare(Labels.changeText({ code: "updated" }), "Updated");
        compare(Labels.changeText({ code: "merged" }), "Merged");
        compare(Labels.changeLine({ code: "approved" }), "Changed: Approved");
        compare(Labels.changeText(null), "");
    }

    // Sort menu wording (one label per Filters.SORT_ORDERS entry) and the button tooltip.
    function test_sort_texts() {
        compare(["priority", "recent", "oldest", "repo", "created"].map(o => Labels.sortText(o)),
                ["Priority", "Most recent activity", "Waiting longest", "Repository (A–Z)", "Newest created"]);
        compare(Labels.sortText("x"), "x");
    }

    // UT-310: dimension names, group header names and the View button.
    function test_ut310_grouping_texts() {
        compare(["none", "status", "repo", "owner", "reason", "relation", "type"].map(d => Labels.dimensionText(d)),
                ["None", "Status", "Repository", "Organization", "Reason", "Relation", "Type"]);
        compare(["status", "repo", "owner", "reason", "relation", "type"].map(d => Labels.groupText(d, "")),
                ["No status", "No repository", "No organization", "No reason", "No relation", "No type"]);
        compare(Labels.groupText("status", "waiting"), "Waiting on others");
        compare(Labels.groupText("repo", "Acme/api"), "Acme/api");
        compare(Labels.groupText("owner", "Acme"), "Acme");
        compare(Labels.groupText("reason", "new_comment"), "New comment");
        compare(Labels.groupText("reason", "future_code"), "future_code");
        compare(["review_requested", "team_requested", "assigned", "authored", "reviewed"].map(r => Labels.groupText("relation", r)),
                ["Review requested", "Team review requested", "Assigned", "Authored", "Reviewed"]);
        compare(["pr", "issue"].map(k => Labels.groupText("type", k)), ["PRs", "Issues"]);
        compare(Labels.viewButtonText(["status", "repo"], "priority"), "View: Status → Repository · Priority");
        compare(Labels.viewButtonText(["repo"], "oldest"), "View: Repository · Waiting longest");
        compare(Labels.viewButtonText(["none"], "recent"), "View: No grouping · Most recent activity");
    }

    // UT-505: the number before the title, and what the line above it keeps of owner/repo.
    function test_ut505_number_and_repo_text() {
        const item = { repo: "acme/api", number: 41 };
        const cases = [["none", "acme/api"], ["status", "acme/api"], ["reason,type", "acme/api"],
                       ["owner", "api"], ["status,owner", "api"], ["repo", ""], ["type,repo", ""],
                       ["owner,repo", ""], ["repo,owner", ""]];
        for (const [groupBy, text] of cases) {
            compare(Labels.itemRepoText(item, groupBy), text, groupBy);
            compare(Labels.itemNumberText(item, groupBy), "#41", groupBy);
        }
        compare(Labels.itemNumberText(item), "#41");
        compare(Labels.itemRepoText(item, ["owner"]), "api");
        compare(Labels.itemRepoText({ repo: "beta", number: 2 }, "owner"), "beta");
        compare(Labels.itemRefText(item), "acme/api#41");
    }

    // UT-402: the chips a row shows; reasonChips() itself always lists them all.
    function test_ut402_visible_chips() {
        const shown = (item, groupBy) => Labels.reasonChips(item, groupBy).filter(c => !c.inHeader).map(c => c.text);
        const item = { relations: ["authored", "review_requested", "assigned"],
                       reasons: [{ code: "ci_failing" }, { code: "review_requested" }, { code: "assigned" }] };
        for (const groupBy of ["none", "status", "repo,owner,type"])
            compare(shown(item, groupBy), ["CI failing", "Review requested", "Assigned"], groupBy);
        compare(shown(item, "reason"), ["Review requested", "Assigned"]);
        compare(shown(item, "status,reason"), ["Review requested", "Assigned"]);
        compare(shown(item, "relation"), ["CI failing", "Assigned"]);
        compare(shown(item, "relation,reason"), ["Assigned"]);
        compare(Labels.reasonChips(item, "relation,reason").map(c => c.text), ["CI failing", "Review requested", "Assigned"]);
        // more detail than the header has
        const team = { reasons: [{ code: "team_review", team: "acme/platform" }] };
        compare(shown(team, "reason"), ["Team review: @acme/platform"]);
        compare(shown({ reasons: [{ code: "team_review" }] }, "reason"), []);
        compare(shown({ reasons: [{ code: "new_comment", login: "bob" }] }, "reason"), ["New comment by @bob"]);
        compare(shown({ reasons: [{ code: "new_comment" }] }, "reason"), []);
        // listed under another relation, or under Assigned
        compare(shown({ relations: ["team_requested"], reasons: [{ code: "review_requested" }] }, "relation"), ["Review requested"]);
        compare(shown({ relations: ["assigned"], reasons: [{ code: "assigned" }] }, "relation"), ["Assigned"]);
        compare(shown({}, "reason,relation"), []);
    }

    // UT-403: a repository header is short only below its owner.
    function test_ut403_header_text() {
        const repo = { dimension: "repo", value: "acme/api" };
        for (const groupBy of ["owner,repo", "owner,status,repo", "status,owner,repo"])
            compare(Labels.headerText(repo, groupBy), "api", groupBy);
        for (const groupBy of ["repo", "status,repo", "repo,owner", "repo,status,owner"])
            compare(Labels.headerText(repo, groupBy), "acme/api", groupBy);
        compare(Labels.headerText({ dimension: "owner", value: "acme" }, "owner,repo"), "acme");
        compare(Labels.headerText({ dimension: "repo", value: "" }, "owner,repo"), "No repository");
        compare(Labels.headerText({ dimension: "repo", value: "beta" }, "owner,repo"), "beta");
    }

    // Mark as unseen: the menu toggle wording and the row line (no "Changed:" prefix).
    function test_unseen_texts() {
        compare(Labels.seenToggleText(true), "Mark seen");
        compare(Labels.seenToggleText(false), "Mark as unseen");
        compare(Labels.changeText({ code: "unseen" }), "Marked as unseen");
        compare(Labels.changeLine({ code: "unseen" }), "Marked as unseen");
        compare(Labels.changeLine({ code: "merged" }), "Changed: Merged");
        compare(Labels.changeLine(null), "");
    }

    // S6: snooze menu choices, copy confirmations, silenced footer line, Muted page rows.
    function test_item_action_texts() {
        compare(["1h", "4h", "tomorrow", "change"].map(k => Labels.snoozeText(k)),
                ["1 hour", "4 hours", "Tomorrow (09:00)", "Until it changes"]);
        compare(Labels.copiedText("link"), "Link copied");
        compare(Labels.copiedText("checkout"), "Checkout command copied");
        compare(Labels.changeText({ code: "snooze_ended" }), "Snooze ended");
        compare(Labels.mutedText({ repo: "acme/api", number: 41, title: "Add <b>retry</b>" }), "acme/api#41 · Add <b>retry</b>");
    }

    function test_summary_title_plural() {
        compare(Labels.summaryTitle({ kind: "coalesced", counts: { needs_me: 5 } }), "5 items need you");
        compare(Labels.summaryTitle({ kind: "coalesced", counts: { needs_me: 1 } }), "1 item needs you");
        compare(Labels.summaryTitle({ kind: "catch_up", counts: { needs_me: 2, changed: 3 } }), "While you were away");
        compare(Labels.summaryBody({ kind: "catch_up", counts: { needs_me: 2, changed: 3 } }), "2 need you, 3 changed");
    }

    // UT-504: what is said when the star, the filters or both hide items.
    function test_ut504_star_texts() {
        compare(Labels.hiddenText(12, "favorites"), "12 hidden, not in your favorites");
        compare(Labels.hiddenText(1, "favorites"), "1 hidden, not in your favorites");
        compare(Labels.hiddenText(12, "filters"), "12 hidden by filters");
        compare(Labels.hiddenText(1, "filters"), "1 hidden by filters");
        compare(Labels.hiddenText(12, "both"), "12 hidden by favorites and filters");
        compare(Labels.hiddenText(1, "both"), "1 hidden by favorites and filters");
        compare(Labels.noMatchesText("favorites", ""), "No items in your favorite repositories");
        compare(Labels.noMatchesText("favorites", "  "), "No items in your favorite repositories");
        for (const [cause, search] of [["favorites", "x"], ["filters", ""], ["both", ""], ["", "x"]])
            compare(Labels.noMatchesText(cause, search), "No items match your filters", cause);
        compare(Labels.markedAllText(1, 12), "Marked 1 seen · 12 not shown, not affected");
        compare(Labels.markedAllText(12, 1), "Marked 12 seen · 1 not shown, not affected");
        compare([false, true].map(Labels.starText), ["Show only favorites", "Showing only favorites"]);
        compare(Labels.favoriteToggleText("acme/api", false), "Add acme/api to favorites");
        compare(Labels.favoriteToggleText("acme/api", true), "Remove acme/api from favorites");
    }

    function test_filter_and_scope_texts() {
        compare(Labels.groupHeaderText("Needs me", 2, 0, false), "Needs me, 2 items, level 1, expanded");
        compare(Labels.groupHeaderText("acme/api", 1, 1, true), "acme/api, 1 item, level 2, collapsed");
        compare(Labels.sectionCountText(5, 5), "5");
        compare(Labels.sectionCountText(2, 5), "2/5");
        compare(Labels.hiddenText(7), "7 hidden by filters");
        compare(Labels.markedAllText(6, 3), "Marked 6 seen · 3 not shown, not affected");
        compare(Labels.markedAllText(1, 0), "Marked 1 seen");
        compare(Labels.silencedParts({ out_of_scope: 4, snoozed: 2, muted: 1 }).map(p => p.text).join(" · "),
                "4 out of scope · 2 snoozed · 1 muted");
        compare(Labels.silencedParts({ out_of_scope: 0, snoozed: 0, muted: 1 }).map(p => p.key), ["muted"]);
        compare(Labels.silencedParts({}), []);
    }

    function test_snoozed_entry_text() {
        const now = new Date(2026, 11, 23, 14, 0).getTime();
        const later = new Date(2026, 11, 23, 15, 0).toISOString();
        const tomorrow = new Date(2026, 11, 24, 9, 0).toISOString();
        const entry = { id: "I_1", repo: "acme/web", number: 310, title: "Flaky login test" };
        compare(Labels.snoozedEntryText(Object.assign({ until: later }, entry), now),
                "acme/web#310 · Flaky login test · until " + Labels.formatTime(later));
        compare(Labels.snoozedEntryText(Object.assign({ until: tomorrow }, entry), now),
                "acme/web#310 · Flaky login test · until " + Labels.formatDateTime(tomorrow));
        compare(Labels.snoozedEntryText(Object.assign({ until: null }, entry), now),
                "acme/web#310 · Flaky login test · until it changes");
    }

    function test_unknown_code_is_never_empty() {
        compare(Labels.reasonText({ code: "brand_new_reason" }), "brand_new_reason");
        compare(Labels.changeText({ code: "brand_new_change" }), "brand_new_change");
        compare(Labels.sectionText("elsewhere"), "elsewhere");
        compare(Labels.errorText({ code: "brand_new_error" }, "github.com"), "brand_new_error");
    }

    function test_sections_and_tooltip() {
        compare(Labels.sectionText("needs_me"), "Needs me");
        compare(Labels.sectionText("waiting"), "Waiting on others");
        compare(Labels.tooltipCounts({ needs_me: 3, anyChanged: 2, waiting: 5 }), "3 need you · 2 changed · 5 waiting");
        compare(Labels.tooltipCounts({ needs_me: 1, anyChanged: 0, waiting: 1 }), "1 needs you · 0 changed · 1 waiting");
    }

    function test_badge_cap() {
        compare(Labels.badgeText(0), "");
        compare(Labels.badgeText(3), "3");
        compare(Labels.badgeText(99), "99");
        compare(Labels.badgeText(120), "99+");
    }

    function test_errors() {
        compare(Labels.errorText({ code: "gh_missing" }, "github.com"), "GitHub CLI not found");
        compare(Labels.errorText({ code: "gh_unauthenticated" }, "ghe.acme.io"), "Not signed in to GitHub (ghe.acme.io)");
        compare(Labels.errorText({ code: "api_error", detail: "Bad credentials" }, "github.com"), "GitHub error: Bad credentials");
        compare(Labels.errorText({ code: "backend_crashed" }, "github.com"), "Review Radar backend failed — see logs");
        verify(Labels.errorText({ code: "offline", cachedAt: "2026-12-23T14:02:00Z" }, "github.com").indexOf("Offline — showing data from ") === 0);
        compare(Labels.errorText(null, "github.com"), "");
    }

    function test_relative_time() {
        const now = new Date(2026, 11, 23, 18, 0, 0).getTime();
        compare(Labels.relativeTime(new Date(now - 20 * 1000).toISOString(), now), "now");
        compare(Labels.relativeTime(new Date(now - 3 * 60000).toISOString(), now), "3m");
        compare(Labels.relativeTime(new Date(now - 2 * 3600000).toISOString(), now), "2h");
        compare(Labels.relativeTime(new Date(2026, 11, 22, 9, 0, 0).toISOString(), now), "Yesterday");
        compare(Labels.relativeTime(null, now), "");
    }

    function test_updated_text() {
        const now = Date.UTC(2026, 11, 23, 18, 0, 0);
        compare(Labels.updatedText("2026-12-23T17:59:30Z", now), "Updated just now");
        compare(Labels.updatedText("2026-12-23T17:59:00Z", now), "Updated 1 minute ago");
        compare(Labels.updatedText("2026-12-23T17:55:00Z", now), "Updated 5 minutes ago");
        compare(Labels.updatedText("2026-12-23T16:00:00Z", now), "Updated 2 hours ago");
        compare(Labels.updatedText(null, now), "");
    }

    function test_installed_translator_is_used() {
        Labels.install((t, ...a) => "T:" + t, (c, t, ...a) => "C:" + t, (s, p, n, ...a) => "P:" + (n === 1 ? s : p));
        compare(Labels.reasonText({ code: "ci_failing" }), "T:CI failing");
        compare(Labels.summaryTitle({ kind: "coalesced", counts: { needs_me: 2 } }), "P:%1 items need you");
        Labels.install(null, null, null);
        compare(Labels.reasonText({ code: "ci_failing" }), "CI failing");
    }

    function test_popup_texts() {
        compare(Labels.popupTitle({ itemId: "x", transition: "entered_needs_me", reason: { code: "review_requested" } }),
                "Review requested");
        compare(Labels.popupTitle({ itemId: "x", transition: "became_changed", change: { code: "checks", from: "running", to: "failing" } }),
                "CI: running → failing");
        compare(Labels.popupTitle({ itemId: "x", transition: "entered_waiting", reason: { code: "awaiting_review" } }),
                "Awaiting review");
        compare(Labels.popupTitle(null), "");
        compare(Labels.popupBody({ repo: "acme/api", number: 41, title: "Add retry to uploader" }),
                "acme/api#41 · Add retry to uploader");
        compare(Labels.popupBody(null), "");
    }

    function test_error_banners() {
        const offline = Labels.errorBanner({ code: "offline", cachedAt: "2026-12-23T14:02:00Z" }, "github.com");
        compare([offline.type, offline.action], ["warning", "retry"]);
        verify(offline.text.indexOf("Offline — showing data from ") === 0);
        const limited = Labels.errorBanner({ code: "rate_limited", retryAt: "2026-12-23T18:40:00Z" }, "github.com");
        compare([limited.type, limited.action], ["warning", ""]);
        verify(limited.text.indexOf("GitHub rate limit reached — resumes at ") === 0);
        const slow = Labels.errorBanner({ code: "secondary_rate_limit", retryAt: "2026-12-23T18:12:00Z" }, "github.com");
        compare([slow.type, slow.action], ["warning", ""]);
        verify(slow.text.indexOf("GitHub asked us to slow down — retrying at ") === 0);
        const api = Labels.errorBanner({ code: "api_error", detail: "Something broke" }, "github.com");
        compare([api.type, api.text, api.action], ["error", "GitHub error: Something broke", "retry"]);
        const crash = Labels.errorBanner({ code: "backend_crashed" }, "github.com");
        compare([crash.type, crash.text, crash.action], ["error", "Review Radar backend failed — see logs", "retry"]);
        const unauth = Labels.errorBanner({ code: "gh_unauthenticated" }, "ghe.acme.io");
        compare([unauth.type, unauth.text, unauth.action], ["error", "Not signed in to GitHub (ghe.acme.io)", "copy_login"]);
        compare(Labels.errorBanner({ code: "gh_missing" }, "github.com").text, "GitHub CLI not found. Install the gh package");
        compare(Labels.errorBanner(null, "github.com"), null);
    }

    function test_rate_texts() {
        verify(Labels.lowBudgetText({ mode: "low_budget", resetAt: "2026-12-23T18:40:00Z" })
               .indexOf("Low API budget — slowing down until ") === 0);
        compare(Labels.lowBudgetText({ mode: "low_budget" }), "Low API budget — slowing down");
        compare(Labels.lowBudgetText({ mode: "normal" }), "");
        compare(Labels.lowBudgetText(null), "");
        verify(Labels.refreshBlockedText("2026-12-23T18:40:00Z").indexOf("Rate limit — resumes at ") === 0);
    }
}
