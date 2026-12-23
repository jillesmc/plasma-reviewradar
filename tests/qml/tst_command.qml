import QtQuick
import QtTest

import "../../contents/ui/command.js" as Command

// UT-106: shq() quoting survives a POSIX shell. UT-107: seq ordering.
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

    function test_parse_result() {
        compare(Command.parseResult({ "exit code": 0, "stdout": "{\"seq\": 3}", "stderr": "" }).snapshot.seq, 3);
        compare(Command.parseResult({ "exit code": 1, "stdout": "", "stderr": "Traceback" }).error.code, "backend_crashed");
        compare(Command.parseResult({ "exit code": 0, "stdout": "not json", "stderr": "" }).error.code, "backend_crashed");
        compare(Command.parseResult({ "exit code": 0, "stdout": "[1]", "stderr": "" }).error.code, "backend_crashed");
    }
}
