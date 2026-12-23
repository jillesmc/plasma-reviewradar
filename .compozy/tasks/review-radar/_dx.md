# Developer Experience: Review Radar

This is the public-surface contract for Review Radar. It covers:

- the backend CLI that QML and operators call;
- the snapshot JSON it prints;
- the widget configuration keys;
- the test hooks;
- the `pw` workflow.

Companions: `_spec.md`, where Part II serves this surface, and `_tests.md`, where the integration and E2E journeys use these exact invocations.

Paths are relative to the installed package (`~/.local/share/plasma/plasmoids/com.jilles.reviewradar/`) or to the source repo (`~/git/plasmoids/com.jilles.reviewradar/`).

## Golden Path

```console
$ gh auth status --hostname github.com | head -2
github.com
  ✓ Logged in to github.com account octocat (keyring)

$ pw check com.jilles.reviewradar
OK  com.jilles.reviewradar (0 errors, 0 warnings)

$ pw apply com.jilles.reviewradar
installed com.jilles.reviewradar → ~/.local/share/plasma/plasmoids/com.jilles.reviewradar
plasmashell restarted (pid 4121 → 5310)
widget already on panel 0

$ python3 contents/code/radar.py poll --host github.com --instance 42 --dry-run | jq -c '{counts, top: .items[0] | {repo, number, status, reasons}}'
{"counts":{"needs_me":2,"changed":1,"anyChanged":2,"waiting":6,"snoozed":0,"muted":0,"out_of_scope":3},"top":{"repo":"acme/api","number":41,"status":"needs_me","reasons":[{"code":"review_requested"}]}}
```

The panel icon now shows a `2` badge, a changed dot and a waiting ring. Clicking it opens the popup with *Needs me (2)*, *Changed (1)* and *Waiting on others (6)*.

## CLI

`contents/code/radar.py`. It is Python 3 stdlib only, and is invoked as `python3 radar.py <verb> …`. All verbs take `--host HOST` (default `github.com`) and `--instance ID` (the widget's `Plasmoid.id`; default `cli`, so terminal runs never touch a widget's state unless asked). All verbs print JSON to stdout and diagnostics to stderr.

The backend returns **codes and parameters only**. Every word the user sees, and every time format, is produced in QML by `contents/ui/labels.js` with `i18n()`/`i18np()` and `Qt.locale()`. The English texts in this document are the `labels.js` copy, shown for clarity.

### `poll`

```
radar.py poll --host HOST --instance ID [--settings JSON] [--force] [--dry-run]
```

- `--settings`: JSON object with the keys of § KConfig (QML passes them all). Missing keys take their defaults, and out-of-range values are clamped.
- `--force`: the user pressed refresh. It skips the interval wait. It does not skip backoff or the 10 s manual minimum (tracked in state as `full.lastManualAt`).
- `--dry-run`: compute and print, but do not write state and do not emit events (`events` is always empty).

Success, with a full query run (exit 0):

```json
{
  "schema": 1,
  "seq": 318,
  "ok": true,
  "host": "github.com",
  "account": "octocat",
  "instance": "42",
  "fetchedAt": "2026-12-23T18:03:00Z",
  "source": "graphql",
  "notifications": "200",
  "nextPollAt": "2026-12-23T18:04:00Z",
  "rate": { "remaining": 4876, "limit": 5000, "resetAt": "2026-12-23T18:40:00Z", "lastCost": 21, "mode": "normal" },
  "dnd": false,
  "counts": { "needs_me": 2, "changed": 1, "anyChanged": 2, "waiting": 6, "snoozed": 1, "muted": 0, "out_of_scope": 3 },
  "truncated": [],
  "items": [
    {
      "id": "PR_kwDOAbc123",
      "kind": "pr",
      "repo": "acme/api",
      "number": 41,
      "title": "Add retry to uploader",
      "url": "https://github.com/acme/api/pull/41",
      "author": "alice",
      "isDraft": false,
      "state": "OPEN",
      "relations": ["review_requested"],
      "teams": [],
      "status": "needs_me",
      "section": "needs_me",
      "reasons": [{ "code": "review_requested" }],
      "changed": true,
      "change": { "code": "new" },
      "terminal": null,
      "createdAt": "2026-12-01T09:12:00Z",
      "updatedAt": "2026-12-23T18:01:12Z"
    },
    {
      "id": "PR_kwDOAbc777",
      "kind": "pr",
      "repo": "octocat/dotfiles",
      "number": 9,
      "title": "Bump nvim config",
      "url": "https://github.com/octocat/dotfiles/pull/9",
      "author": "octocat",
      "isDraft": false,
      "state": "OPEN",
      "relations": ["authored"],
      "teams": [],
      "status": "needs_me",
      "section": "needs_me",
      "reasons": [{ "code": "ci_failing" }],
      "changed": true,
      "change": { "code": "checks", "from": "running", "to": "failing" },
      "terminal": null,
      "createdAt": "2026-12-20T14:03:00Z",
      "updatedAt": "2026-12-23T17:59:40Z"
    }
  ],
  "silenced": {
    "muted": [],
    "snoozed": [{ "id": "I_kwDOZ9", "repo": "acme/web", "number": 310, "title": "Flaky login test", "until": "2026-12-23T22:00:00Z" }]
  },
  "events": {
    "baseline": false,
    "summary": null,
    "sound": "needs_me",
    "popups": [
      { "itemId": "PR_kwDOAbc123", "transition": "entered_needs_me", "reason": { "code": "review_requested" } }
    ]
  },
  "warnings": [],
  "error": null
}
```

Field notes:

- `seq` increases on every snapshot of this instance. QML ignores a snapshot whose `seq` is lower than the last one it applied.
- `items` contains only **visible** items, meaning in scope, not snoozed and not muted. They are already ordered: section order, then severity, then `updatedAt` descending. This is the popup's *Priority* sort; the other sort orders are applied by QML inside each section.
- `createdAt` is the item's GitHub creation time (`null` for items from a state written before the field existed, until the next full query). It drives only the *Newest created* sort and is never part of the fingerprint.
- `section` ∈ `needs_me | changed | waiting`. `status` ∈ `needs_me | waiting`.
- `reasons` is a list of `{ "code", "login"?, "team"? }` objects using the stable codes from § Reason codes, for example `{ "code": "new_comment", "login": "alice" }` or `{ "code": "team_review", "team": "acme/platform" }`.
- `change` is `null` or `{ "code", "from"?, "to"?, "login"? }` using the codes from § Change codes.
- Popups carry `itemId`, `transition` and the top `reason` (or `change` for `became_changed`). QML builds the title and body from the item and `labels.js`.
- `terminal` ∈ `null | "MERGED" | "CLOSED"`.
- `source` ∈ `graphql | cache`. `cache` means no full query was due; `items` comes from state.
- `notifications` ∈ `"200" | "304" | "skip" | "unavailable"`.
- `rate.mode` ∈ `normal | low_budget | exhausted | secondary_backoff`.
- `events.sound` ∈ `null | "needs_me" | "changed" | "waiting"`. It is already resolved for priority and for disabled classes. It is `null` when `dnd` is true, on baseline, and when there are no transitions.
- `events.summary` is either `null` or `{ "kind": "coalesced" | "catch_up", "counts": { "needs_me": 5 }, "itemIds": [ … ] }`. QML renders it as "5 items need you" or "While you were away" / "2 need you, 3 changed" with `i18np`. It counts only classes whose popups are enabled; when none are, it is `null`. When `summary` is set, `popups` is empty.
- `counts.changed` is the *Changed* section count. `counts.anyChanged` counts every visible item with `changed = true`, including needs-me rows; it drives the icon dot and enables *Mark all as seen*.
- `truncated` holds entries like `{ "relation": "authored", "shown": 200, "total": 260 }`.
- `warnings` holds codes from § Errors that do not block the poll, for example `notifications_unavailable`.

Cached tick, when nothing is due or a notifications check returned 304 (exit 0): the same shape, with `"source": "cache"`, `"notifications": "304"` and empty `events`.

Error snapshot (exit 0; the cached items are preserved):

```json
{
  "schema": 1, "seq": 319, "ok": false, "host": "github.com", "account": "octocat", "instance": "42",
  "fetchedAt": "2026-12-23T14:02:00Z", "source": "cache", "notifications": "skip",
  "nextPollAt": "2026-12-23T18:05:00Z",
  "rate": { "remaining": 4876, "limit": 5000, "resetAt": "2026-12-23T18:40:00Z", "lastCost": 21, "mode": "normal" },
  "dnd": false, "counts": { "needs_me": 2, "changed": 1, "anyChanged": 2, "waiting": 6, "snoozed": 1, "muted": 0, "out_of_scope": 3 },
  "truncated": [], "items": [ "…cached items…" ], "silenced": { "muted": [], "snoozed": [] },
  "events": { "baseline": false, "summary": null, "sound": null, "popups": [] },
  "warnings": [],
  "error": { "code": "offline", "cachedAt": "2026-12-23T14:02:00Z", "retryAt": "2026-12-23T18:05:00Z", "detail": "dial tcp: lookup api.github.com: no such host" }
}
```

Exit codes:

- `0`: a snapshot was printed (check `ok`).
- `2`: usage error, with the message on stderr. Example: `radar.py: error: argument --settings: invalid JSON: Expecting value: line 1 column 1`.
- `1`: crash, with a traceback on stderr.

### `act`

```
radar.py act --host HOST seen ID [ID…]
radar.py act --host HOST seen-all [--except ID…]
radar.py act --host HOST unseen ID [ID…]
radar.py act --host HOST snooze ID (--for 1h|4h | --until-tomorrow | --until-change)
radar.py act --host HOST mute ID
radar.py act --host HOST unmute ID
radar.py act --host HOST reset
```

Output (exit 0) is the same snapshot shape as `poll` with `"source": "cache"` and empty `events`, so QML re-renders at once:

```console
$ python3 radar.py act --host github.com --instance 42 seen PR_kwDOAbc123 | jq -c '.counts'
{"needs_me":1,"changed":1,"anyChanged":1,"waiting":7,"snoozed":1,"muted":0,"out_of_scope":3}
```

- `seen-all --except` receives the ids hidden by the current view filters (US-009).
- `unseen` makes seen items show as changed again (`change.code = "unseen"`) until they are seen. It never produces a popup or a sound, then or on later polls (`_spec.md` Business Rules › Changed › Mark as unseen).
- `act` never calls the network: it changes user fields under the lock and rebuilds the items from the persisted state, with the same item shape as a `graphql` snapshot.
- `reset` takes the exclusive lock, prints `{ "schema": 1, "ok": true, "reset": "github.com-octocat-42" }` and deletes the state file.
- Unknown id: exit 0, with `"warnings": ["unknown_item"]` and the state unchanged.

### `state`

```console
$ python3 radar.py state --host github.com --instance 42 | jq '.items["PR_kwDOAbc777"] | {status, reasons, facts, seenAt, notified}'
{
  "status": "needs_me",
  "reasons": [{ "code": "ci_failing" }],
  "facts": { "checks": "FAILURE", "reviewDecision": "REVIEW_REQUIRED", "mergeable": "MERGEABLE", "lastComment": "octocat@2026-12-23T17:10:00Z" },
  "seenAt": "2026-12-23T17:40:00Z",
  "notified": ["entered_needs_me:ci_failing"]
}
```

It prints the raw state file (schema in `_spec.md` Data Models). It does not take the lock for writing. With no state yet, it prints `{ "schema": 1, "items": {} }`.

### `check-sound`

```console
$ python3 radar.py check-sound --event message-attention
{ "available": true, "player": "/usr/bin/canberra-gtk-play", "dnd": false }

$ python3 radar.py check-sound --file ~/sounds/ping.oga
{ "available": true, "player": "/usr/bin/canberra-gtk-play", "dnd": false, "file": "/home/u/sounds/ping.oga", "fileOk": true }
```

The settings page uses it to enable or disable the sound controls and to validate custom files. Possible failures:

- no player: `{ "available": false, "player": null, … }`;
- unreadable file: `"fileOk": false`.

### `list-sounds`

```console
$ python3 radar.py list-sounds | jq -c '{theme, themes, folder, n: (.sounds | length), first: .sounds[0]}'
{"theme":"ocean","themes":["ocean","freedesktop"],"folder":"/usr/share/sounds/ocean/stereo","n":65,"first":{"id":"alarm-clock-elapsed","theme":"ocean","file":"/usr/share/sounds/ocean/stereo/alarm-clock-elapsed.oga","source":"event:alarm-clock-elapsed"}}
```

The Notifications settings page runs it once on open to fill the sound picker. It scans `sounds/<theme>/stereo` under `XDG_DATA_HOME`, then each `XDG_DATA_DIRS` entry, for `.oga`, `.ogg`, `.wav` and `.flac` files.

- `themes`: the scan order — the KDE theme (`kdeglobals` `[Sounds] Theme`, Plasma's default `ocean` when unset) and what its `index.theme` inherits, then `ocean`, then `freedesktop`. A theme name that is not a plain name is ignored.
- `sounds`: one entry per id (file name without extension), the first theme and data dir winning, sorted by id. `source` is what the picker stores: `event:<id>` when canberra-gtk-play resolves the id through the theme chain or `freedesktop`, else `file:<path>`.
- `folder`: where *Custom file…* starts (the first existing `stereo` folder of the chain, else the first `sounds` folder, else `null`).
- Codes only: the picker words ids through `labels.js` (`soundEventText`: known ids get a label, others their file name in words, "Phone incoming call"). Exit 0 always; nothing installed gives `"sounds": []`.

### Reason codes

Labels are the `labels.js` copy (`i18n`), not backend output.

| Code | Label (QML) | Status |
| --- | --- | --- |
| `review_requested` | Review requested | needs_me |
| `team_review` | Team review: @org/team | needs_me |
| `changes_requested` | Changes requested | needs_me |
| `ci_failing` | CI failing | needs_me |
| `conflict` | Conflict | needs_me |
| `ready_to_merge` | Ready to merge | needs_me |
| `new_comment` | New comment by @login | needs_me |
| `assigned` | Assigned | needs_me |
| `awaiting_review` | Awaiting review | waiting |
| `checks_running` | Checks running | waiting |
| `checking_mergeable` | Checking mergeability | waiting |
| `awaiting_author` | Awaiting author | waiting |
| `open` | Open | waiting |

### Change codes

The `change` object's `code`, with its parameters and the QML label:

| Code | Parameters | Label (QML) |
| --- | --- | --- |
| `new` | — | New |
| `merged` / `closed` / `reopened` | — | Merged / Closed / Reopened |
| `checks` | `from`, `to` ∈ `running`, `failing`, `passing`, `none` | CI: running → failing |
| `approved` / `changes_requested` | — | Approved / Changes requested |
| `conflict` / `conflict_resolved` | — | Conflict / Conflict resolved |
| `ready` / `draft` | — | Marked ready / Converted to draft |
| `comment` / `review` | `login` (never my own login: my own comment or review alone is an implicit seen, not a change) | New comment by @x / New review by @x |
| `rerequested` | — | Review re-requested |
| `snooze_ended` | — | Snooze ended |
| `unseen` | — | Marked as unseen (the row line has no "Changed:" prefix) |
| `updated` | — | Updated (fallback: a fact changed with no specific code, e.g. assignees, or no seen facts exist) |

## KConfig

`contents/config/main.xml`, group `General`. Defaults as shipped:

```ini
[General]
ghHost=github.com                 # host passed to gh --hostname; one per instance
notificationsInterval=60          # s, 60–600; fast change check (ETag, free when unchanged)
fullInterval=180                  # s, 120–3600; full GraphQL refresh (~21 points each)
includeTeamRequests=false         # track PRs requesting a team I belong to
includeDrafts=false               # track draft PRs
includeAssigned=true              # track issues/PRs assigned to me
excludedRepos=                    # StringList: "acme", "acme/legacy"
botsAsHumans=                     # StringList of logins, e.g. "renovate[bot]"
notifyNeedsMe=true                # KDE popup on entering Needs me
notifyChanged=false               # KDE popup on becoming Changed
notifyWaiting=false               # KDE popup on entering Waiting
soundNeedsMe=true
soundChanged=true
soundWaiting=false              # off by default: every new PR enters Waiting
soundNeedsMeSource=event:message-attention     # "event:<id>" or "file:<abs path>"
soundChangedSource=event:message-new-instant
soundWaitingSource=event:message-sent-instant
filterTypes=                      # StringList ⊆ pr,issue (empty = all)
filterRelations=                  # ⊆ authored,review_requested,reviewed,assigned,team_requested
filterSections=                   # ⊆ needs_me,changed,waiting
filterReasons=                    # ⊆ reason codes
filterRepos=                      # owner or owner/repo values
collapsedSections=                # ⊆ needs_me,changed,waiting
sortOrder=priority                # priority | recent | oldest | repo | created (in-section popup sort)
```

Observable effects:

- Scope keys (`includeTeamRequests`, `includeDrafts`, `includeAssigned`, `excludedRepos`, `botsAsHumans`) change what the backend tracks and notifies on the next poll.
- `filter*` keys change only the popup list.
- `collapsedSections` remembers collapsed headers.
- `sortOrder` changes only the order of the rows inside each popup section; an unknown value reads as `priority`.
- `notify*` and `sound*` keys control popups and sounds per class.

## Test hooks (environment)

| Variable | Effect |
| --- | --- |
| `RADAR_GH=/path/to/fake-gh` | Executable used instead of `gh`. The test suite and `pw preview` fixtures use a fake that serves recorded responses. |
| `RADAR_STATE_DIR=/tmp/rr` | State directory instead of `${XDG_STATE_HOME:-~/.local/state}/reviewradar`. |
| `RADAR_FAKE_SCENARIO=<name>` | Read by `tests/fake_gh.py`: picks the fixture set (`scenario_mixed`, `scenario_rerequest`, `scenario_long_text`, `scenario_120_needs`, `scenario_260_authored`, `scenario_step1`/`step2`) or a failure mode (`offline`, `unauth`, `secondary`, `rate_exhausted`, `slow`, `crash`). |
| `RADAR_NOW=2026-12-23T18:00:00Z` | Frozen clock for deterministic snooze, catch-up and backoff tests. |
| `RADAR_DND=1` / `RADAR_DND=0` | Forces the DND reading (skips DBus). |

```console
$ RADAR_GH=tests/fake_gh.py RADAR_STATE_DIR=$(mktemp -d) RADAR_NOW=2026-12-23T18:00:00Z \
    python3 contents/code/radar.py poll --settings '{}' | jq -c '.events'
{"baseline":true,"summary":null,"sound":null,"popups":[]}
```

## Errors

The snapshot carries only `error.code` plus `cachedAt`, `retryAt` and `detail`. The UI text below is the `labels.js` copy; times are formatted with `Qt.locale()`.

| Code | Condition | UI text (QML) | Action pointed to |
| --- | --- | --- | --- |
| `gh_missing` | `gh` (or `RADAR_GH`) not executable | "GitHub CLI not found" | "Install the gh package" |
| `gh_unauthenticated` | gh reports not logged in for host, or HTTP 401 | "Not signed in to GitHub (github.com)" | copyable `gh auth login --hostname github.com` |
| `offline` | DNS/connection failure or 20 s timeout | "Offline — showing data from 14:02" | automatic retry at `retryAt`; *Retry* button |
| `rate_limited` | `rateLimit.remaining == 0` or "API rate limit exceeded" | "GitHub rate limit reached — resumes at 18:40" | none; refresh disabled until `resetAt` |
| `secondary_rate_limit` | HTTP 403/429 with `Retry-After` or "secondary rate limit" (checked before any other 403 mapping) | "GitHub asked us to slow down — retrying at 18:12" | none; automatic |
| `api_error` | any other non-2xx/GraphQL `errors[]` | "GitHub error: <detail>" (GitHub's own message, shown verbatim) | *Retry* |
| `backend_crashed` | (QML-side) non-zero exit or unparsable stdout | "Review Radar backend failed — see logs" | *Retry*; `pw logs com.jilles.reviewradar` |
| `notifications_unavailable` | `/notifications` 403/404 without secondary-limit signals (warning, not error) | Settings → General note "Fast checks unavailable for this login; updating every 3 min" | `gh auth refresh -s notifications` |
| `state_reset` | corrupt state moved aside (warning) | no UI; stderr line `state corrupt, moved to …corrupt-<ts>` | none |
| `unknown_item` | `act` on an id not in state (warning) | no UI | none |

## pw workflow (from the kde-widgets plugin)

| Step | Command | Result |
| --- | --- | --- |
| Lint and validate | `pw check com.jilles.reviewradar` | metadata, English rule, qmllint, py_compile, theme lint |
| Live preview with fixtures | `RADAR_GH=$PWD/tests/fake_gh.py pw preview com.jilles.reviewradar --watch` | plasmoidviewer reloads on save |
| Apply to the real panel | `pw apply com.jilles.reviewradar` | install, restart plasmashell, keep the widget on the panel |
| Unit and integration tests | `python3 -m unittest discover -s tests` | `OK` |
| Screenshots | `pw screenshots com.jilles.reviewradar` | light/dark full view, panel icon, config page into `docs/screenshots/` and the README |
| Publish | `pw publish com.jilles.reviewradar` | creates the public `plasma-reviewradar` repo; release-please takes over |
