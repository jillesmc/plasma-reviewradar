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

    function test_summary_title_plural() {
        compare(Labels.summaryTitle({ kind: "coalesced", counts: { needs_me: 5 } }), "5 items need you");
        compare(Labels.summaryTitle({ kind: "coalesced", counts: { needs_me: 1 } }), "1 item needs you");
        compare(Labels.summaryTitle({ kind: "catch_up", counts: { needs_me: 2, changed: 3 } }), "While you were away");
        compare(Labels.summaryBody({ kind: "catch_up", counts: { needs_me: 2, changed: 3 } }), "2 need you, 3 changed");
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
}
