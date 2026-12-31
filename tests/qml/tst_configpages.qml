import QtQuick
import QtTest

import "../../contents/ui/configpages.js" as ConfigPages
import "../../contents/ui/labels.js" as Labels

// S7 settings pages: the API hint from rate.lastCost (US-035.AC-2), the fast-check
// note (US-031.EC-1), backend command lines and the sound source picker (US-018).
TestCase {
    name: "ConfigPages"

    function shellUnquote(word) {
        verify(word.charAt(0) === "'" && word.charAt(word.length - 1) === "'", word);
        return word.slice(1, -1).replace(/'\\''/g, "'");
    }

    function test_api_hint_uses_last_cost() {
        // Before the first full run (no lastCost) the estimate is 14 points: 280/h at 180 s.
        compare(ConfigPages.lastCost({ rate: { lastCost: null } }), null);
        compare(ConfigPages.lastCost(null), null);
        compare(ConfigPages.pointsPerHour(null, 180), 280);
        compare(Labels.apiHintText(ConfigPages.pointsPerHour(null, 180)), "≈ 280 API points per hour");
        // The real query costs ~21: the hint follows the last snapshot.
        compare(ConfigPages.lastCost({ rate: { lastCost: 21 } }), 21);
        compare(ConfigPages.pointsPerHour(21, 180), 420);
        compare(ConfigPages.pointsPerHour(21, 3600), 21);
        compare(ConfigPages.pointsPerHour(14, 120), 420);
        compare(ConfigPages.pointsPerHour(0, 180), 280);
        compare(Labels.apiHintText(1), "≈ 1 API point per hour");
    }

    function test_fast_checks_note() {
        verify(ConfigPages.fastChecksUnavailable({ notifications: { unavailable: true } }));
        verify(!ConfigPages.fastChecksUnavailable({ notifications: { unavailable: false } }));
        verify(!ConfigPages.fastChecksUnavailable({ schema: 1, items: {} }));
        verify(!ConfigPages.fastChecksUnavailable(null));
        compare(Labels.fastChecksUnavailableText(180), "Fast checks unavailable for this login; updating every 3 min");
        compare(Labels.fastChecksUnavailableText(150), "Fast checks unavailable for this login; updating every 150 seconds");
        compare(ConfigPages.refreshScopeCommand("github.com"), "gh auth refresh -s notifications");
        compare(ConfigPages.refreshScopeCommand("ghe.acme.io"), "gh auth refresh -s notifications --hostname ghe.acme.io");
    }

    // IT-506, the rules: what the Favorites page suggests.
    function test_it506_suggestions() {
        const state = { items: { a: { node: { repo: "acme/web" } }, b: { node: { repo: "Acme/api" } }, c: { node: { repo: "acme/API" } },
                                 d: { node: { repo: "<b>x</b>/y" } }, e: {}, f: null } };
        const tracked = ConfigPages.trackedRepos(state);
        compare(tracked, ["Acme/api", "acme/web"]);
        for (const none of [null, {}, { error: { code: "x" }, items: state.items }])
            compare(ConfigPages.trackedRepos(none), []);
        compare(ConfigPages.suggestions(tracked, [], ""), ["Acme/api", "acme/web"]);
        compare(ConfigPages.suggestions(tracked, ["ACME/API"], ""), ["acme/web"]);
        compare(ConfigPages.suggestions(tracked, [], "WE"), ["acme/web"]);
        compare(ConfigPages.suggestions(tracked, [], "acme/web"), []);
        compare(ConfigPages.suggestions(tracked, [], "zzz"), []);
    }

    function test_commands() {
        compare(ConfigPages.stateCommand("/x/radar.py", "github.com", "42"),
                "python3 '/x/radar.py' state --host 'github.com' --instance '42'");
        compare(ConfigPages.checkSoundCommand("/x/radar.py", "event:bell", "changed"),
                "python3 '/x/radar.py' check-sound --event 'bell'");
        compare(ConfigPages.checkSoundCommand("/x/radar.py", "", "changed"),
                "python3 '/x/radar.py' check-sound --event 'message-new-instant'");
        const cmd = ConfigPages.checkSoundCommand("/x/radar.py", "file:/home/u/it's here.oga", "needs_me");
        const tail = cmd.slice(cmd.indexOf("--file ") + 7);
        compare(shellUnquote(tail), "/home/u/it's here.oga");
    }

    function test_parse_json() {
        compare(ConfigPages.parseJson({ "exit code": 0, stdout: "{\"available\": false}" }).available, false);
        compare(ConfigPages.parseJson({ "exit code": 1, stdout: "{}" }), null);
        compare(ConfigPages.parseJson({ "exit code": 0, stdout: "nope" }), null);
        compare(ConfigPages.parseJson({ "exit code": 0, stdout: "[1]" }), null);
    }

    function test_parse_source() {
        compare(ConfigPages.parseSource("event:bell", "needs_me"), { kind: "event", value: "bell" });
        compare(ConfigPages.parseSource("file:/a/b.oga", "needs_me"), { kind: "file", value: "/a/b.oga" });
        compare(ConfigPages.parseSource("file:relative.oga", "waiting"), { kind: "event", value: "message-sent-instant" });
        compare(ConfigPages.parseSource("event:a b", "changed"), { kind: "event", value: "message-new-instant" });
        compare(ConfigPages.parseSource(undefined, "needs_me"), { kind: "event", value: "message-attention" });
    }

    function test_sound_options() {
        const defaults = ConfigPages.soundOptions("event:message-attention", "needs_me");
        compare(defaults.length, ConfigPages.THEME_SOUNDS.length + 1);
        compare(defaults[defaults.length - 1].kind, ConfigPages.CUSTOM);
        compare(ConfigPages.optionIndex(defaults, "event:message-attention", "needs_me"), 0);
        // Every default class sound is offered by the picker.
        verify(ConfigPages.THEME_SOUNDS.indexOf("message-new-instant") >= 0);
        verify(ConfigPages.THEME_SOUNDS.indexOf("message-sent-instant") >= 0);

        const file = ConfigPages.soundOptions("file:/home/u/ping.oga", "changed");
        compare(file.length, ConfigPages.THEME_SOUNDS.length + 2);
        const at = ConfigPages.optionIndex(file, "file:/home/u/ping.oga", "changed");
        compare(file[at], { kind: "file", value: "/home/u/ping.oga" });

        const custom = ConfigPages.soundOptions("event:phone-incoming-call", "waiting");
        const idx = ConfigPages.optionIndex(custom, "event:phone-incoming-call", "waiting");
        compare(custom[idx], { kind: "event", value: "phone-incoming-call", id: "phone-incoming-call" });
    }

    // UT-127: the picker lists the system theme sounds from `radar.py list-sounds`.
    function test_ut127_sound_options_from_list() {
        const sounds = [
            { id: "bell", source: "event:bell" },
            { id: "pop", source: "file:/usr/share/sounds/other/stereo/pop.oga" },
            { id: "bad", source: "event:a b" },
            { id: "", source: "event:x" }
        ];
        const opts = ConfigPages.soundOptions("event:bell", "changed", sounds);
        compare(opts, [{ kind: "event", value: "bell", id: "bell" },
                       { kind: "file", value: "/usr/share/sounds/other/stereo/pop.oga", id: "pop" },
                       { kind: ConfigPages.CUSTOM, value: "" }]);
        compare(ConfigPages.optionIndex(opts, "file:/usr/share/sounds/other/stereo/pop.oga", "changed"), 1);
        compare(ConfigPages.optionSource(opts[0]), "event:bell");
        compare(ConfigPages.optionSource(opts[1]), "file:/usr/share/sounds/other/stereo/pop.oga");
        compare(ConfigPages.optionSource(opts[2]), "");
        // the stored default not in the list is still offered (and selected)
        const kept = ConfigPages.soundOptions("event:message-attention", "needs_me", sounds);
        compare(ConfigPages.optionIndex(kept, "event:message-attention", "needs_me"), 2);
        // an empty list falls back to THEME_SOUNDS
        compare(ConfigPages.soundOptions("event:bell", "changed", []).length, ConfigPages.THEME_SOUNDS.length + 1);
        compare(ConfigPages.listSoundsCommand("/x y/radar.py"), "python3 '/x y/radar.py' list-sounds");
    }

    function test_dialog_folder() {
        compare(ConfigPages.dialogFolder("file:/home/u/My Sounds/a.oga", "needs_me", "/usr/share/sounds/ocean/stereo"),
                "file:///home/u/My%20Sounds");
        compare(ConfigPages.dialogFolder("event:bell", "needs_me", "/usr/share/sounds/ocean/stereo"),
                "file:///usr/share/sounds/ocean/stereo");
        compare(ConfigPages.dialogFolder("event:bell", "needs_me", null), "file:///usr/share/sounds");
        // "#" and "?" stay inside the path, never a fragment or query (R2-003)
        compare(ConfigPages.dialogFolder("file:/home/u/Sounds #2/why?/ping.oga", "changed", null),
                "file:///home/u/Sounds%20%232/why%3F");
    }

    function test_paths_and_names() {
        compare(ConfigPages.localPath("file:///home/u/my%20ping.oga"), "/home/u/my ping.oga");
        compare(ConfigPages.localPath("/plain/path.oga"), "/plain/path.oga");
        compare(ConfigPages.baseName("/home/u/ping.oga"), "ping.oga");
        compare(ConfigPages.fileSource("/a.oga"), "file:/a.oga");
        compare(ConfigPages.eventSource("bell"), "event:bell");
        compare(Labels.soundEventText("message-attention"), "Attention");
        compare(Labels.soundEventText("phone-incoming-call"), "Phone incoming call");
        compare(Labels.soundEventText(""), "");
    }
}
