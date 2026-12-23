import QtQuick
import QtTest

import "../../contents/ui/command.js" as Command

// UT-106: shq() quoting survives a POSIX shell. UT-107: seq ordering.
// S4: events plan (popups/summary/sound per applied snapshot), sound command, refresh-blocked window.
TestCase {
    name: "Command"

    // Minimal POSIX sh word splitter (unquoted, '…', "…" and backslash), enough to
    // read back what `sh -c` would pass as argv for the strings command.js builds.
    function shellSplit(line) {
        const words = [];
        let cur = "", inWord = false, i = 0;
        while (i < line.length) {
            const c = line[i];
            if (c === "'") {
                const end = line.indexOf("'", i + 1);
                if (end < 0)
                    throw new Error("unterminated single quote");
                cur += line.slice(i + 1, end);
                inWord = true;
                i = end + 1;
            } else if (c === '"') {
                i += 1;
                while (i < line.length && line[i] !== '"') {
                    if (line[i] === "\\" && '$`"\\\n'.indexOf(line[i + 1]) >= 0)
                        i += 1;
                    cur += line[i];
                    i += 1;
                }
                if (i >= line.length)
                    throw new Error("unterminated double quote");
                inWord = true;
                i += 1;
            } else if (c === "\\") {
                cur += line[i + 1];
                inWord = true;
                i += 2;
            } else if (c === " " || c === "\t" || c === "\n") {
                if (inWord)
                    words.push(cur);
                cur = "";
                inWord = false;
                i += 1;
            } else {
                if ("|&;<>()$`*?[#~".indexOf(c) >= 0 && !inWord)
                    throw new Error("unquoted shell metacharacter " + c);
                cur += c;
                inWord = true;
                i += 1;
            }
        }
        if (inWord)
            words.push(cur);
        return words;
    }

    function test_shq_roundtrip() {
        const nasty = ["/home/u/My Sounds/it's.oga", "", "a'b'c", "$(rm -rf ~)", "`id`", "x\"y", "back\\slash",
                       "semi;colon && pipe | star *", "new\nline"];
        for (const s of nasty)
            compare(shellSplit(Command.shq(s)), [s], "quoting " + JSON.stringify(s));
    }

    function test_poll_command_settings_roundtrip() {
        const config = {
            ghHost: "github.com",
            notificationsInterval: 60,
            fullInterval: 180,
            excludedRepos: ["acme/legacy", "evil'; touch /tmp/pwned; '"],
            soundNeedsMeSource: "file:/home/u/My Sounds/it's.oga",
            includeDrafts: false,
            notAKey: "ignored"
        };
        const settings = Command.settingsObject(config);
        verify(!("notAKey" in settings));
        const cmd = Command.pollCommand("/opt/pkg dir/contents/code/radar.py", "github.com", "42", settings, false);
        const argv = shellSplit(cmd);
        compare(argv.slice(0, 7), ["python3", "/opt/pkg dir/contents/code/radar.py", "poll", "--host", "github.com",
                                   "--instance", "42"]);
        compare(argv[7], "--settings");
        const parsed = JSON.parse(argv[8]);
        compare(parsed.excludedRepos, config.excludedRepos);
        compare(parsed.soundNeedsMeSource, config.soundNeedsMeSource);
        compare(parsed.includeDrafts, false);
        compare(argv.length, 9);
        const forced = shellSplit(Command.pollCommand("/r.py", "github.com", "42", settings, true));
        compare(forced[forced.length - 1], "--force");
    }

    function test_act_commands() {
        const seen = shellSplit(Command.actCommand("/r.py", "ghe.acme.io", "7", {}, "seen", ["PR_a", "I_b'c"]));
        compare(seen.slice(2), ["act", "--host", "ghe.acme.io", "--instance", "7", "--settings", "{}", "seen", "PR_a", "I_b'c"]);
        const all = shellSplit(Command.actCommand("/r.py", "github.com", "7", {}, "seen-all", []));
        compare(all[all.length - 1], "seen-all");
        const except = shellSplit(Command.actCommand("/r.py", "github.com", "7", {}, "seen-all", ["X1", "X2"]));
        compare(except.slice(-4), ["seen-all", "--except", "X1", "X2"]);
    }

    // Mark as unseen: ids are shell-quoted like seen; an unknown verb builds nothing.
    function test_unseen_command() {
        const unseen = shellSplit(Command.actCommand("/r.py", "github.com", "7", {}, "unseen", ["PR_a", "I_b'c $(x)"]));
        compare(unseen.slice(2), ["act", "--host", "github.com", "--instance", "7", "--settings", "{}",
                                  "unseen", "PR_a", "I_b'c $(x)"]);
        compare(Command.actCommand("/r.py", "github.com", "7", {}, "unseen; rm -rf ~", ["PR_a"]), "");
        compare(Command.actCommand("/r.py", "github.com", "7", {}, "reset", []), "");
    }

    // S6: snooze, mute and unmute act commands survive the shell; an unknown snooze kind builds nothing.
    function test_snooze_and_mute_commands() {
        const argv = (cmd) => shellSplit(cmd).slice(3);
        const base = ["--host", "github.com", "--instance", "7", "--settings", "{}"];
        compare(argv(Command.actCommand("/r.py", "github.com", "7", {}, "snooze", ["PR_a"], "1h")),
                base.concat(["snooze", "PR_a", "--for", "1h"]));
        compare(argv(Command.actCommand("/r.py", "github.com", "7", {}, "snooze", ["PR_a"], "4h")).slice(-2), ["--for", "4h"]);
        compare(argv(Command.actCommand("/r.py", "github.com", "7", {}, "snooze", ["I_b'c"], "tomorrow")).slice(-3),
                ["snooze", "I_b'c", "--until-tomorrow"]);
        compare(argv(Command.actCommand("/r.py", "github.com", "7", {}, "snooze", ["PR_a"], "change")).slice(-1), ["--until-change"]);
        compare(Command.actCommand("/r.py", "github.com", "7", {}, "snooze", ["PR_a"], "2h; rm -rf ~"), "");
        compare(argv(Command.actCommand("/r.py", "github.com", "7", {}, "mute", ["PR_a"])), base.concat(["mute", "PR_a"]));
        compare(argv(Command.actCommand("/r.py", "github.com", "7", {}, "unmute", ["PR_a"])), base.concat(["unmute", "PR_a"]));
        compare(shellSplit(Command.stateCommand("/r 1.py", "ghe.acme.io", "7")),
                ["python3", "/r 1.py", "state", "--host", "ghe.acme.io", "--instance", "7"]);
    }

    // UT-064: checkout command for a PR on github.com; issues get none.
    function test_ut064_checkout_command() {
        const pr = { kind: "pr", repo: "acme/api", number: 41, url: "https://github.com/acme/api/pull/41" };
        compare(Command.checkoutCommand(pr, "github.com"), "gh pr checkout 41 -R acme/api");
        compare(Command.checkoutCommand(pr, ""), "gh pr checkout 41 -R acme/api");
        compare(Command.checkoutCommand(pr, " GitHub.com "), "gh pr checkout 41 -R acme/api");
        compare(Command.checkoutCommand({ kind: "issue", repo: "acme/api", number: 7 }, "github.com"), null);
        compare(Command.checkoutCommand(null, "github.com"), null);
    }

    // UT-065: any other host uses the full PR URL, which carries the host.
    function test_ut065_checkout_command_ghe() {
        const pr = { kind: "pr", repo: "acme/api", number: 41, url: "https://ghe.acme.io/acme/api/pull/41" };
        compare(Command.checkoutCommand(pr, "ghe.acme.io"), "gh pr checkout https://ghe.acme.io/acme/api/pull/41");
        compare(Command.checkoutCommand({ kind: "pr", repo: "acme/api", number: 41 }, "ghe.acme.io"),
                "gh pr checkout https://ghe.acme.io/acme/api/pull/41");
    }

    // Muted settings page: muted entries of a `state` document, sorted; others ignored.
    function test_muted_entries() {
        const state = { items: {
            "B": { muted: true, node: { repo: "acme/web", number: 3, title: "Web" } },
            "A2": { muted: true, node: { repo: "acme/api", number: 41, title: "Retry" } },
            "A1": { muted: true, node: { repo: "acme/api", number: 9, title: "Old" } },
            "C": { muted: false, node: { repo: "acme/api", number: 1, title: "Shown" } },
            "D": { muted: true, node: null }
        } };
        compare(Command.mutedEntries(state).map(e => e.id), ["A1", "A2", "B"]);
        compare(Command.mutedEntries(state)[1], { id: "A2", repo: "acme/api", number: 41, title: "Retry" });
        compare(Command.mutedEntries({ schema: 1, items: {} }), []);
        compare(Command.mutedEntries(null), []);
    }

    function test_should_apply_ordering() {
        compare(Command.shouldApply(318, 317), false);
        compare(Command.shouldApply(318, 318), false);
        compare(Command.shouldApply(318, 319), true);
        compare(Command.shouldApply(-1, 1), true);
        compare(Command.shouldApply(-1, undefined), false);
    }

    function test_is_due() {
        const now = Date.UTC(2026, 11, 23, 18, 0, 0);
        compare(Command.isDue("2026-12-23T18:03:00Z", now, false), false);
        compare(Command.isDue("2026-12-23T18:03:00Z", now, true), true);
        compare(Command.isDue("2026-12-23T17:59:00Z", now, false), true);
        compare(Command.isDue(null, now, false), true);
    }

    function test_is_due_sub_second_boundary() {
        // R1-003: the backend read 18:00:01 for a tick at 18:00:00.900, so nextPollAt is 18:01:01Z;
        // the next tick at 18:01:00.900 is due (not skipped until 18:02:00.900).
        const tick = Date.UTC(2026, 11, 23, 18, 1, 0, 900);
        compare(Command.isDue("2026-12-23T18:01:01Z", tick, false), true);
        compare(Command.isDue("2026-12-23T18:01:01Z", Date.UTC(2026, 11, 23, 18, 1, 0, 0), false), true);
        compare(Command.isDue("2026-12-23T18:01:01Z", Date.UTC(2026, 11, 23, 18, 0, 59, 999), false), false);
        compare(Command.isDue("2026-12-23T18:01:01Z", Date.UTC(2026, 11, 23, 18, 0, 0, 900), false), false);
    }

    function test_parse_result() {
        compare(Command.parseResult({ "exit code": 0, "stdout": "{\"seq\": 3}", "stderr": "" }).snapshot.seq, 3);
        compare(Command.parseResult({ "exit code": 1, "stdout": "", "stderr": "Traceback" }).error.code, "backend_crashed");
        compare(Command.parseResult({ "exit code": 0, "stdout": "not json", "stderr": "" }).error.code, "backend_crashed");
        compare(Command.parseResult({ "exit code": 0, "stdout": "[1]", "stderr": "" }).error.code, "backend_crashed");
    }

    readonly property string detached: " >/dev/null 2>&1 &"

    function test_sound_command_event() {
        const cmd = Command.soundCommand("event:message-attention", "needs_me");
        verify(cmd.endsWith(detached));
        compare(shellSplit(cmd.slice(0, -detached.length)), ["canberra-gtk-play", "-i", "message-attention"]);
        const bell = Command.soundCommand("event:bell", "changed");
        compare(shellSplit(bell.slice(0, -detached.length)), ["canberra-gtk-play", "-i", "bell"]);
    }

    function test_sound_command_file_falls_back() {
        const path = "/home/u/My Sounds/it's $(id).oga";
        const cmd = Command.soundCommand("file:" + path, "changed");
        verify(cmd.startsWith("{ ") && cmd.endsWith("; }" + detached));
        const inner = cmd.slice(2, -("; }".length + detached.length)).split(" || ");
        compare(inner.length, 2);
        compare(shellSplit(inner[0]), ["canberra-gtk-play", "-f", path]);
        compare(shellSplit(inner[1]), ["canberra-gtk-play", "-i", "message-new-instant"]);
    }

    function test_sound_command_malformed_uses_default() {
        for (const bad of ["", "event:", "event:a b", "event:'; rm -rf ~; '", "file:relative.oga", "beep", null]) {
            const cmd = Command.soundCommand(bad, "waiting");
            compare(shellSplit(cmd.slice(0, -detached.length)), ["canberra-gtk-play", "-i", "message-sent-instant"],
                    "source " + JSON.stringify(bad));
        }
        compare(Command.SOUND_SOURCE_KEYS.waiting, "soundWaitingSource");
    }

    function snap(events, extra) {
        const out = { seq: 5, dnd: false, items: [{ id: "PR_1", repo: "acme/api", number: 41, title: "T" },
                                                   { id: "PR_2", repo: "acme/web", number: 7, title: "U" }],
                      events: events };
        for (const k in extra || {})
            out[k] = extra[k];
        return out;
    }

    function test_events_plan_popups_and_sound() {
        const popup = { itemId: "PR_1", transition: "entered_needs_me", reason: { code: "review_requested" } };
        const ghost = { itemId: "PR_gone", transition: "entered_needs_me", reason: { code: "ci_failing" } };
        const plan = Command.eventsPlan(snap({ baseline: false, summary: null, sound: "needs_me", popups: [popup, ghost] }));
        compare(plan.popups.length, 1);
        compare(plan.popups[0].item.number, 41);
        compare(plan.popups[0].popup, popup);
        compare(plan.summary, null);
        compare(plan.sound, "needs_me");
    }

    function test_events_plan_summary_baseline_dnd() {
        const summary = { kind: "coalesced", counts: { needs_me: 5 }, itemIds: ["PR_1", "PR_2"] };
        const coalesced = Command.eventsPlan(snap({ baseline: false, summary: summary, sound: "needs_me", popups: [] }));
        compare(coalesced.summary, summary);
        compare(coalesced.popups.length, 0);
        const base = Command.eventsPlan(snap({ baseline: true, summary: null, sound: "needs_me",
                                               popups: [{ itemId: "PR_1", transition: "entered_needs_me" }] }));
        compare([base.popups.length, base.summary, base.sound], [0, null, null]);
        const quiet = Command.eventsPlan(snap({ baseline: false, summary: null, sound: "changed", popups: [] }, { dnd: true }));
        compare(quiet.sound, null);
        compare(Command.eventsPlan(null).popups.length, 0);
        compare(Command.eventsPlan({ seq: 1 }).sound, null);
    }

    function test_refresh_blocked_until() {
        const now = Date.UTC(2026, 11, 23, 18, 0, 0);
        const exhausted = { rate: { mode: "exhausted", resetAt: "2026-12-23T18:40:00Z" } };
        compare(Command.refreshBlockedUntil(exhausted, now), "2026-12-23T18:40:00Z");
        compare(Command.refreshBlockedUntil(exhausted, Date.UTC(2026, 11, 23, 18, 40, 0)), "");
        compare(Command.refreshBlockedUntil({ rate: { mode: "low_budget", resetAt: "2026-12-23T18:40:00Z" } }, now), "");
        compare(Command.refreshBlockedUntil({ rate: { mode: "secondary_backoff" } }, now), "");
        compare(Command.refreshBlockedUntil(null, now), "");
    }
}
