#!/usr/bin/env python3
"""Review Radar backend CLI (single entry point; Python 3 standard library only).

    radar.py poll  --host HOST --instance ID [--settings JSON] [--force] [--dry-run]
    radar.py act   --host HOST --instance ID [--settings JSON] seen ID [ID...]
    radar.py act   --host HOST --instance ID [--settings JSON] seen-all [--except ID...]
    radar.py act   --host HOST --instance ID [--settings JSON] unseen ID [ID...]
    radar.py act   --host HOST --instance ID snooze ID (--for 1h|4h | --until-tomorrow | --until-change)
    radar.py act   --host HOST --instance ID mute ID
    radar.py act   --host HOST --instance ID unmute ID
    radar.py act   --host HOST --instance ID reset
    radar.py state --host HOST --instance ID
    radar.py check-sound (--event ID | --file PATH)
    radar.py list-sounds

Every verb prints exactly one JSON document to stdout (codes and parameters,
never user-facing text) and diagnostics to stderr. Exit 0 whenever JSON was
printed (error snapshots included), 2 on usage errors, 1 on a crash.
"""

import argparse
import json
import sys

from radar import dnd
from radar.poller import act, poll, read_state, reset
from radar.settings import parse_settings
from radar.sound import check_sound, list_sounds


def _settings_json(text: str) -> dict:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid JSON: {exc}") from None
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("invalid JSON: expected an object")
    return value


def _common(parser: argparse.ArgumentParser, nested: bool = False) -> None:
    """--host/--instance/--settings on a verb; nested parsers accept them again
    after the action word without overriding values given before it."""

    def default(value):
        return argparse.SUPPRESS if nested else value

    parser.add_argument("--host", default=default("github.com"), help="GitHub host (default github.com)")
    parser.add_argument("--instance", default=default("cli"), help="widget instance id (default cli)")
    parser.add_argument("--settings", type=_settings_json, default=default({}),
                        help="settings JSON object (KConfig keys)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="radar.py", description="Review Radar backend")
    verbs = parser.add_subparsers(dest="verb", required=True)

    p_poll = verbs.add_parser("poll", help="fetch, classify and print a snapshot")
    _common(p_poll)
    p_poll.add_argument("--force", action="store_true", help="user refresh: skip the interval wait")
    p_poll.add_argument("--dry-run", action="store_true", help="do not write state, emit no events")
    p_poll.add_argument("--json", action="store_true", help=argparse.SUPPRESS)  # output is always JSON

    p_act = verbs.add_parser("act", help="change user fields and print a cache snapshot")
    _common(p_act)
    actions = p_act.add_subparsers(dest="action", required=True)
    p_seen = actions.add_parser("seen", help="mark items seen")
    _common(p_seen, nested=True)
    p_seen.add_argument("ids", nargs="+", metavar="ID")
    p_all = actions.add_parser("seen-all", help="mark every visible item seen")
    _common(p_all, nested=True)
    p_all.add_argument("--except", dest="except_ids", nargs="*", default=[], metavar="ID")
    p_unseen = actions.add_parser("unseen", help="mark items unseen (changed again until seen, no notification)")
    _common(p_unseen, nested=True)
    p_unseen.add_argument("ids", nargs="+", metavar="ID")
    p_snooze = actions.add_parser("snooze", help="hide an item until a time or until it changes")
    _common(p_snooze, nested=True)
    p_snooze.add_argument("id", metavar="ID")
    when = p_snooze.add_mutually_exclusive_group(required=True)
    when.add_argument("--for", dest="snooze", choices=("1h", "4h"), help="hide for 1 or 4 hours")
    when.add_argument("--until-tomorrow", dest="snooze", action="store_const", const="tomorrow",
                      help="hide until 09:00 local time tomorrow")
    when.add_argument("--until-change", dest="snooze", action="store_const", const="change",
                      help="hide until the item changes on GitHub")
    for name, text in (("mute", "hide an item until unmuted"), ("unmute", "show a muted item again")):
        p_mute = actions.add_parser(name, help=text)
        _common(p_mute, nested=True)
        p_mute.add_argument("id", metavar="ID")
    p_reset = actions.add_parser("reset", help="delete this account's state for the instance")
    _common(p_reset, nested=True)

    p_state = verbs.add_parser("state", help="print the raw state file")
    _common(p_state)
    p_state.add_argument("--json", action="store_true", help=argparse.SUPPRESS)

    p_sound = verbs.add_parser("check-sound", help="report whether sounds can play (and a custom file is usable)")
    _common(p_sound)
    which = p_sound.add_mutually_exclusive_group(required=True)
    which.add_argument("--event", metavar="ID", help="theme sound event id, e.g. message-attention")
    which.add_argument("--file", metavar="PATH", help="custom sound file to validate")
    p_list = verbs.add_parser("list-sounds", help="list the system theme sounds for the settings page")
    _common(p_list)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    settings = parse_settings(args.settings)
    if args.verb == "poll":
        out = poll(args.host, args.instance, settings, force=args.force, dry_run=args.dry_run)
    elif args.verb == "state":
        out = read_state(args.host, args.instance)
    elif args.verb == "check-sound":
        out = check_sound(file=args.file, dnd_on=dnd.inhibited())
    elif args.verb == "list-sounds":
        out = list_sounds()
    elif args.action == "reset":
        out = reset(args.host, args.instance)
    elif args.action == "snooze":
        out = act(args.host, args.instance, settings, "snooze", ids=[args.id], snooze=args.snooze)
    elif args.action in ("mute", "unmute"):
        out = act(args.host, args.instance, settings, args.action, ids=[args.id])
    elif args.action in ("seen", "unseen"):
        out = act(args.host, args.instance, settings, args.action, ids=args.ids)
    else:
        out = act(args.host, args.instance, settings, "seen-all", except_ids=args.except_ids)
    json.dump(out, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
