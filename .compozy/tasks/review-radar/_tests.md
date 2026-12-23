# Test Specification: Review Radar

This is the canonical test contract for Review Radar. It is a companion to `_spec.md`. It is derived from:

- `_user_stories.md` (behavior);
- `_spec.md` Part II (components);
- `_dx.md` (CLI journeys);
- `_uiux.md` (UI journeys).

## Strategy

- **Frameworks and harnesses**: Python `unittest` (stdlib), with the tests in `tests/`.
  - Fixtures are real GraphQL and REST responses, recorded once from the live API, anonymized (logins `octocat`, `alice`, `bob`, `coderabbitai`; repos `acme/*`), and stored in `tests/fixtures/`.
  - The fake gh (`tests/fake_gh.py`) is selected through `RADAR_GH`. It maps the argv pattern to a fixture file and can emit:
    - status lines such as `HTTP/2.0 304 Not Modified`;
    - stderr variants;
    - exit codes;
    - delays, for the timeout tests.
  - Time is frozen with `RADAR_NOW`. State lives in a `tempfile.TemporaryDirectory` through `RADAR_STATE_DIR`. DND is forced with `RADAR_DND`.
- **Execution**:
  - `python3 -m unittest discover -s tests -v` for the Python unit and integration suites. The release workflow runs it before packaging.
  - `/usr/lib/qt6/bin/qmltestrunner -input tests/qml` for the QML JS helpers (UT-060–UT-065, UT-105–UT-107).
  - QML views have no automated harness. Their gate is `pw check` (qmllint Qt6 + theme lint + English rule).
  - The UI E2E checks are manual runs through `pw preview` with fixture scenarios, then `pw apply` on the real panel. Each is recorded with `pw screenshots` where visual.
- **Conventions**:
  - Table-driven `subTest` for the classification matrices.
  - One test module per backend module: `test_classify.py`, `test_diff.py`, `test_gh.py`, `test_state.py`, `test_cli.py`.
  - Unit tests of `classify` and `diff` do no I/O.

## Coverage Matrix

| Source | Behavior | Unit | Integration | E2E |
| --- | --- | --- | --- | --- |
| US-001 | Badge count, 99+ cap, none at 0 | UT-040 | IT-001 | E2E-001 |
| US-001.EC-1 | Silenced items do not count | UT-041 | — | — |
| US-001.EC-2 | Narrow vertical panel readability | — | — | E2E-002 |
| US-001.EC-3 | Error keeps cached badge, dimmed | — | IT-009 | E2E-007 |
| US-002 | Dot and ring | UT-040 | — | E2E-001 |
| US-002.EC-1 | Badge+dot placement | — | — | E2E-002 |
| US-002.EC-2 | Theme switch recolors | — | — | E2E-008 |
| US-003 | Pulse on increase only | — | — | E2E-003 |
| US-003.EC-1 | Instant animations → no pulse | — | — | E2E-003 |
| US-003.EC-2 | No pulse on baseline | UT-030 (baseline flag) | — | E2E-003 |
| US-004 | Tooltip counts/freshness | — | — | E2E-001 |
| US-004.EC-1 | "Checking GitHub…" before first poll | — | — | E2E-006 |
| US-005 | Section order, hide empty, collapse persists | UT-042 | — | E2E-001 |
| US-005.AC-4 | Ordering inside section | UT-043 | — | — |
| US-005.EC-1 | All clear placeholder | — | — | E2E-006 |
| US-005.EC-2 | No matches placeholder | UT-060 | — | E2E-005 |
| US-006 | Row content, chips, draft/team | UT-044 | — | E2E-001 |
| US-006.EC-1 | Two-line elide + tooltip | — | — | E2E-002 |
| US-006.EC-2 | Markup shown literally | — | — | E2E-002 (fixture title `<b>x</b> **y**`) |
| US-006.EC-3 | Long repo middle-elide | — | — | E2E-002 |
| US-007 | Open marks seen | UT-024 | IT-006 | E2E-004 |
| US-007.EC-1 | Terminal item removed after open | UT-022 | — | — |
| US-008 | Mark seen clears changed/new_comment/assigned | UT-024, UT-025 | IT-006 | E2E-004 |
| US-008.EC-1 | Persistent reason stays | UT-025 | — | — |
| US-008.EC-2 | Changes again → changed again | UT-021 | — | — |
| US-008.EC-3 | Seen then poll on same data → not changed | UT-098, UT-099 | — | — |
| US-008.EC-4 | Seen during a running poll is kept | UT-104 | IT-022 | — |
| US-009 | Mark all seen except filtered | UT-026 | IT-007 | E2E-005 |
| US-009.EC-1 | Disabled when nothing changed | — | — | E2E-004 |
| Mark as unseen (ADJUST1) | Seen item shows changed again, silently, until seen; own action clears it | UT-117, UT-118, UT-119, UT-120 | IT-027 | E2E-004 |
| US-010 | Width 30gu, 75% max height, vertical scroll only | — | — | E2E-002 |
| US-010.EC-1 | Left vertical panel placement | — | — | E2E-002 |
| US-010.EC-2 | Header/banners pinned on small screen | — | — | E2E-002 (viewer `--size 460x700`) |
| US-011 | Each needs-me reason | UT-001–UT-007 | IT-001 | — |
| US-011.EC-1 | mergeable UNKNOWN | UT-008 | — | — |
| US-011.EC-2 | Null rollup → ready possible | UT-009 | — | — |
| US-011.EC-3 | Multiple reasons ordered | UT-010 | — | — |
| US-011.EC-4 | My own latest comment | UT-011 | — | — |
| US-012 | Waiting reasons | UT-012–UT-015 | — | — |
| US-013 | Change detection + summary | UT-020 | — | — |
| US-013.AC-3 | Title-only edit not changed | UT-016 | — | — |
| US-013.EC-1 | Revert before seen → not changed | UT-021 | — | — |
| US-013.EC-2 | New item after baseline → "New" | UT-023 | — | — |
| US-013 (own actions) | My own review/approval is not a change; changes by others still count | UT-111, UT-112, UT-113, UT-114 | — | — |
| US-014 | Merged/closed shown once | UT-022 | IT-004 | — |
| US-014.EC-1 | Deleted/inaccessible dropped | UT-027 | IT-004 | — |
| US-014.EC-2 | Withdrawn request dropped silently | UT-028 | — | — |
| US-014.EC-3 | Reopened returns | UT-029 | — | — |
| US-014.EC-4 | Search flapping / cap → no re-announce, snooze kept | UT-100, UT-101 | — | — |
| US-015 | Bot → changed only; botsAsHumans | UT-017, UT-018 | — | — |
| US-015.EC-1 | Missing author non-human | UT-019 | — | — |
| US-016 | Re-request returns to Needs me | UT-005 | IT-002 | — |
| US-017 | Popup on entering needs-me only (default) | UT-031 | IT-002 | E2E-009 |
| US-017.AC-4 | notifyChanged popup | UT-032 | — | — |
| US-017.EC-1 | >3 → summary | UT-033 | — | — |
| US-017.EC-2 | No repeat while condition holds | UT-034 | IT-003 | — |
| US-017.EC-3 | Recurrence re-notifies | UT-035 | — | — |
| US-018 | Default sounds, per-class source, test button | UT-036 | IT-010 | E2E-010 |
| US-018.EC-1 | Missing custom file → default + message | UT-037 | IT-010 | E2E-010 |
| US-018.EC-2 | No player → controls disabled | — | IT-010 | E2E-010 |
| US-018 (system sounds, ADJUST1) | Picker lists the installed theme sounds; dialog starts in the theme folder | UT-124, UT-125, UT-126, UT-127 | IT-028 | E2E-010 |
| US-019 | One sound, priority | UT-036 | — | — |
| US-019.EC-1 | Disabled class falls through | UT-038 | — | — |
| US-020 | DND: no sound, popup still sent | UT-039 | IT-011 | E2E-009 |
| US-020.EC-1 | DND unreadable → off | — | IT-011 | — |
| US-021 | Baseline silent; catch-up summary | UT-030, UT-050 | IT-005 | — |
| US-021.EC-1 | Corrupt state → baseline | UT-070 | IT-005 | — |
| US-021.EC-2 | Account switch → baseline, old kept | UT-071 | IT-012 | — |
| US-022 | Scope switches, exclusions, silenced counts | UT-045, UT-046, UT-080 | IT-013 | E2E-005 |
| US-022.EC-1 | Invalid exclusion rejected | — | — | E2E-011 |
| US-022.EC-2 | Scope widening enters as baseline | UT-051, UT-115 | — | — |
| US-023 | View filters list-only; visible/total | UT-060, UT-061 | — | E2E-005 |
| US-023.EC-1 | Stale saved repo filter shown greyed | — | — | E2E-005 |
| US-024 | Persisted filters + hidden banner | — | — | E2E-005 |
| US-024.EC-1 | Active filter, nothing hidden → no banner | UT-062 | — | E2E-005 |
| US-025 | Text search fields, case-insensitive | UT-063 | — | E2E-005 |
| Popup sort (ADJUST1) | Five orders inside fixed sections; createdAt carried, never a fact | UT-122, UT-123 | IT-001 (createdAt, cost) | E2E-005 |
| US-025.EC-1 | Search not persisted | — | — | E2E-005 |
| US-026 | Snooze options, hidden, return as changed | UT-052, UT-053 | IT-008 | E2E-012 |
| US-026.EC-1 | Until-change returns on change (never on my own comment) | UT-054 | — | — |
| US-026.EC-2 | Snoozed item merged returns once | UT-055 | — | — |
| US-026.EC-3 | Expiry during sleep → catch-up | UT-056 | — | — |
| US-027 | Mute/unmute | UT-057 | IT-008 | E2E-012 |
| US-027.EC-1 | Muted + merged dropped | UT-058 | — | — |
| US-028 | Copy link | — | — | E2E-012 |
| US-029 | Copy checkout command | UT-064 | — | E2E-012 |
| US-029.EC-1 | Absent on issues | UT-064 | — | E2E-012 |
| US-029.EC-2 | GHE host uses URL form | UT-065 | — | — |
| US-030 | gh login, host setting, footer account | UT-090 | IT-014 | E2E-001 |
| US-030.EC-1 | Host without login → gh_unauthenticated | UT-091 | IT-009 | E2E-006 |
| US-030.EC-2 | Instances independent | — | IT-025 | — |
| US-031 | Hybrid timing, ETag free 304; only relevant threads trigger early | UT-081, UT-082, UT-097, UT-116 | IT-003, IT-026 | E2E-013 |
| US-031.EC-1 | notifications unavailable → degraded + warning | UT-083 | IT-015 | — |
| US-031.EC-2 | Pagination to 200 + truncated | UT-092 | IT-016 | — |
| US-032 | Low budget, exhausted, secondary backoff | UT-084, UT-085, UT-086 | IT-017 | E2E-007 |
| US-033 | gh missing, signed out, offline, api error | UT-093–UT-096 | IT-009 | E2E-006, E2E-007 |
| US-033.EC-1 | Backend crash keeps last list | — | — | E2E-007 |
| US-033.EC-2 | Recovery without storm | UT-050 | IT-005 | — |
| US-034 | dry-run, state, reset | — | IT-018, IT-019, IT-020 | — |
| US-035 | Settings pages, ranges | — | — | E2E-011 |
| US-035.EC-1 | Hand-edited interval clamped | UT-087 | — | E2E-011 |
| StateStore | Locking, atomic write, two-phase merge | UT-072, UT-073, UT-104 | IT-021, IT-022 | — |
| Snapshot contract | cache/act items equal graphql items; 25 s deadline | — | IT-023, IT-024 | — |
| labels.js / command builder | Codes → i18n text; shq quoting; seq ordering; unseen wording and command | UT-105, UT-106, UT-107, UT-121 | — | — |
| Differ | anyChanged count; catch-up vs backoff; summaries follow notify | UT-108, UT-102, UT-103 | — | — |
| gh client | `-F` query file; 403 precedence | UT-109, UT-110 | — | — |
| Safety invariant 2 | QML single-flight | — | — | E2E-014 |

## Unit Tests

### Classifier (Spec: Implementation Design › Core Interfaces, `classify`)

- **UT-001** (happy): `classify` — PR node from alias `direct`, author `alice`, my login `octocat`, I am in `reviewRequests` as `User` → status `needs_me`, reasons `("review_requested",)`, relations ⊇ `{"review_requested"}`.
- **UT-002** (happy): authored PR with `reviewDecision="CHANGES_REQUESTED"` → `needs_me`, `"changes_requested"` in reasons.
- **UT-003** (happy): authored PR, last commit rollup `FAILURE` → `"ci_failing"`. Variant with `ERROR` → `"ci_failing"`.
- **UT-004** (happy): authored PR `mergeable="CONFLICTING"` → `"conflict"`.
- **UT-005** (state): PR in both `reviewed` and `direct` (re-requested after my review) → `needs_me`, `"review_requested"`, never `awaiting_author`.
- **UT-006** (happy): authored PR `APPROVED`, rollup `SUCCESS`, `MERGEABLE`, not draft → `("ready_to_merge",)`.
- **UT-007** (happy): authored issue, latest comment by `alice` (`User`) at `18:00`, `seen_at[id]="17:00"` → `"new_comment"`, label `"New comment by @alice"`. Newly assigned item (in `assigned`, absent from prior state) → `"assigned"`.
- **UT-008** (boundary): authored PR `APPROVED`, `SUCCESS`, `mergeable="UNKNOWN"` → `waiting`, `("checking_mergeable",)`. Neither `conflict` nor `ready_to_merge`.
- **UT-009** (boundary): authored PR `APPROVED`, `statusCheckRollup=null`, `MERGEABLE` → `ready_to_merge`.
- **UT-010** (happy): authored PR with `CHANGES_REQUESTED` and `FAILURE` and `CONFLICTING` → reasons ordered `("changes_requested","ci_failing","conflict")`.
- **UT-011** (boundary): latest comment author `octocat` (me) → no `new_comment`.
- **UT-012** (happy): authored PR, `reviewDecision=null`, reviewers requested, rollup `SUCCESS` → `waiting`, `("awaiting_review",)`.
- **UT-013** (happy): authored PR rollup `PENDING` (no other reason) → `waiting`, `"checks_running"` in reasons.
- **UT-014** (happy): PR only in `reviewed`, latest comment by me → `waiting`, `("awaiting_author",)`.
- **UT-015** (happy): authored issue, no new comment → `waiting`, `("open",)`.
- **UT-016** (boundary): same node twice, differing only in `title` → identical `fingerprint`.
- **UT-017** (happy): latest comment author `{login:"coderabbitai", __typename:"Bot"}` on authored PR → no `new_comment`. The fingerprint differs from the previous comment fingerprint.
- **UT-018** (happy): same as UT-017 with `settings.bots_as_humans=["coderabbitai"]` → `new_comment`.
- **UT-019** (boundary): latest comment `author=null` → treated as non-human, no `new_comment`.
- **UT-044** (happy): draft PR with `include_drafts=True` → `is_draft=True`. Team-only request with `include_team_requests=True` → reason `team_review`, `teams=["acme/platform"]`.
- **UT-045** (state): `in_scope` — draft with `include_drafts=False` → `False`. Team-only with `include_team_requests=False` → `False`. Assigned-only with `include_assigned=False` → `False`.
- **UT-046** (happy): query builder — `excluded_repos=["acme","acme/legacy"]` → every query string ends with `archived:false -org:acme -repo:acme/legacy`. Six aliases are present: `authored`, `direct`, `team`, `reviewed`, `issues`, `assigned`.

### Classifier additions

- **UT-122** (boundary): two nodes differing only in `createdAt` → identical fingerprint and facts, `createdAt` not in the facts; `Item.created_at` carries the value (`None` when missing, so the snapshot says `null`; QML sorts it last). `normalize` keeps `createdAt` from the recorded GraphQL node.

### Sound themes (Spec: Business Rules › Notifications and sound › source; `_dx.md` `list-sounds`)

All with a temporary fake XDG tree (`tests/test_sound.py`), never the real `/usr/share`.

- **UT-124** (happy): no KDE theme → themes `ocean, freedesktop`; ids deduplicated (theme order, then `XDG_DATA_HOME` before `XDG_DATA_DIRS`: a user `bell.ogg` beats the system `bell.oga`), sorted; `.license` and non-sound files skipped; every source `event:<id>`; `folder` = the first `ocean/stereo`.
- **UT-125** (state): `kdeglobals` `[Sounds] Theme=mine` with `Inherits=ocean` → `mine, ocean, freedesktop`, mine's files win, ocean ids stay `event:` (inherited), folder = mine's `stereo`. `Theme=other` without inherits → ocean-only sounds are `file:<path>`, freedesktop ids stay `event:`.
- **UT-126** (error): `Theme=../../etc` is ignored; no sound folders at all → `sounds=[]`, `folder=null`.
- **UT-127** (happy): `configpages.js` — `soundOptions(source, cls, sounds)` lists the list-sounds entries (an `event:` or `file:` source, with its id), drops malformed entries, keeps a stored source missing from the list, ends with *Custom file…*; an empty list falls back to `THEME_SOUNDS`; `optionSource()` round-trips; `dialogFolder()` → the custom file's folder (URL-encoded), else the theme folder, else `/usr/share/sounds`; `labels.js` `soundEventText("phone-incoming-call")` → `"Phone incoming call"`.

### Differ / Notifier (Spec: Implementation Design › Core Interfaces, `diff`)

- **UT-020** (happy): prev `seenFingerprint` has checks `PENDING`, now `FAILURE` → `changed=True`, `change={"code":"checks","from":"running","to":"failing"}`.
- **UT-021** (state): seen with `SUCCESS`, poll 2 `FAILURE` (changed), poll 3 `SUCCESS` → `changed=False` on poll 3. After `seen`, poll 4 `FAILURE` → `changed=True` again.
- **UT-022** (state): prev has item open. It is absent from current results, and the node lookup gives `MERGED` → visible with `terminal="MERGED"`, `section="changed"`, `change={"code":"merged"}`. After `seen` the entry is deleted.
- **UT-023** (happy): non-baseline poll with a new id → `changed=True`, `change={"code":"new"}`.
- **UT-024** (happy): `apply_seen(state, id, now)` sets `seenFingerprint=current`, `seenAt=now`. The next `classify` drops `new_comment`. The fingerprint is identical before and after (it holds GitHub facts only).
- **UT-025** (state): item with `ci_failing` + changed, then `seen` → still `needs_me` with `ci_failing`, `changed=False`.
- **UT-026** (happy): `seen-all --except B` with visible A, B, C changed → A and C are not changed, B is still changed.
- **UT-027** (error): absent item whose node lookup returns `null` → entry deleted, no transition.
- **UT-028** (state): absent item whose node lookup returns `OPEN` → entry deleted, no transition, not visible.
- **UT-029** (state): terminal `CLOSED` item reappears in search results as `OPEN` → `terminal=None`, `change={"code":"reopened"}`, status from classification.
- **UT-030** (state): empty prev state (baseline) with 5 items, 2 needs-me → `events.baseline=True`, `popups=[]`, `sound=None`, every item `changed=False`.
- **UT-031** (happy): defaults; one item enters `needs_me` → `popups=[{"itemId":"PR_kwDOAbc123","transition":"entered_needs_me","reason":{"code":"review_requested"}}]`, `sound="needs_me"`. No popup field holds display text.
- **UT-032** (happy): `notify_changed=True`; one `became_changed` → one popup with `transition="became_changed"` and its `change` object.
- **UT-033** (boundary): 4 needs-me transitions → `popups=[]`, `summary={"kind":"coalesced","counts":{"needs_me":4},"itemIds":[…4 ids]}`. With exactly 3 → 3 popups.
- **UT-034** (idempotency): run `diff` twice on identical inputs → the second run has no transitions, no popups, `sound=None`.
- **UT-035** (state): `ci_failing` notified → poll 2 `SUCCESS` (key cleared from `notified`) → poll 3 `FAILURE` → popup again.
- **UT-036** (happy): with all three sound classes enabled, transitions {needs_me×2, changed×1, waiting×3} → `sound="needs_me"`. {changed, waiting} → `"changed"`. {waiting} → `"waiting"`. With default settings, {waiting} → `None` (waiting sound off by default).
- **UT-037** (error): `resolve_sound("file:/nope.oga")` with the file missing → `("event", "message-attention")` for needs_me, plus warning `sound_file_missing`.
- **UT-038** (boundary): `sound_needs_me=False`, transitions {needs_me, changed} → `"changed"`. All disabled → `None`.
- **UT-039** (state): `dnd=True` with a needs-me transition → popup emitted, `sound=None`.
- **UT-050** (state): prev `lastTickAt` and `lastSuccessAt` 45 min ago, `full_interval=180` → catch-up. 2 needs-me + 3 changed with `notify_changed=True` → `summary={"kind":"catch_up","counts":{"needs_me":2,"changed":3},…}`, `popups=[]`, one sound `needs_me`.
- **UT-051** (state): `include_drafts` flips to `True` (stored `scopeHash` differs), 2 drafts appear → treated as baseline for those ids (no popups, `changed=False`), and the new `scopeHash` is stored.
- **UT-052** (happy): `snooze(id, for="4h")` at 18:00 → hidden. At `RADAR_NOW=21:59` still hidden. At 22:00 visible with `changed=True`, `change={"code":"snooze_ended"}`.
- **UT-053** (boundary): `--until-tomorrow` always means 09:00 local on the next calendar date. At 2026-12-23 23:30 → 2026-12-24 09:00. At 2026-12-24 00:30 → 2026-12-25 09:00.
- **UT-054** (state): `--until-change` stores the fingerprint. Same fingerprint → hidden. Different → visible, changed, with the summary of the diff. Only my own comment moved → still hidden, the snooze fingerprint advances; a later bot comment ends it with `comment` by the bot.
- **UT-055** (state): snoozed item merged → visible once with `terminal="MERGED"`.
- **UT-056** (state): snooze until 22:00, next poll at 07:00 (gap > catch-up) → included in the catch-up summary counts.
- **UT-057** (happy): `mute(id)` → not in `items`, counted in `counts.muted`, listed in `silenced.muted`. `unmute` → visible again, `changed=False`.
- **UT-058** (state): muted item merged → entry deleted, not visible, no transition.
- **UT-098** (state): item in *Needs me* only for `new_comment` → `seen` → next `diff` on identical GitHub data → `changed=False`, no transitions, `sound=None`.
- **UT-099** (state): same as UT-098 for an item in *Needs me* only for `assigned`.
- **UT-100** (state): an open item absent from search, but the node lookup shows I am still a requested reviewer → kept unchanged; it keeps its snooze; no transition. When the lookup shows no relation → hidden with `orphanSince=now`; present again within 3 days → restored with no transition; after 3 days absent → entry deleted.
- **UT-101** (boundary): relation `authored` reported in `truncated` → items of that relation absent from the page are not looked up or removed.
- **UT-102** (state): `rate.mode="low_budget"`, ticks ran every 60 s, the last full run 9 min ago → no catch-up summary (self-imposed wait).
- **UT-103** (state): catch-up with 2 needs-me + 3 changed and default `notify_changed=False` → `summary.counts={"needs_me":2}`; with all popups disabled → `summary=None`, sound still `needs_me`.
- **UT-111** (state): review-requested PR, seen; I submit a comment review on github.com (my request removed, relation `reviewed`) → `changed=False`, `change=None`, section `waiting`, transition only `entered_waiting`, sound `None` (defaults); `seenFingerprint`/`seenFacts` equal the current ones; the same data again (all sounds on) → no transitions, no sound.
- **UT-112** (state): my approval moves `reviewDecision` `REVIEW_REQUIRED` → `APPROVED` and removes my request, `notifyChanged=true`, changed sound on → no `became_changed`, no popup, no sound, `changed=False`.
- **UT-113** (happy): after my review was absorbed, bob comments → `changed=True`, `change={"code":"comment","login":"bob"}`, `entered_needs_me:new_comment`, sound `needs_me`; checks go `FAILURE` instead → `became_changed` `checks`, sound `changed`. My review plus a checks change in the same poll → not absorbed, summary `checks passing → failing`.
- **UT-114** (boundary): `own_change_only` — my comment → True; my review + decision move + my request removed → True; team request removed with `team_requested` → True. False for: decision move without my review, my comment + decision move, bob's request removed, an added request, a team removed without `team_requested`, checks moved, someone else's comment, nothing moved, no seen facts, empty login.
- **UT-115** (state, R1-005): an `acme/legacy` item is excluded (absent from search, never looked up) and closes; the exclusion is removed and a cache tick and an `act` evaluate first → it stays hidden, `inScope=False`, `scopeHash` kept, no events; the next full query looks it up `CLOSED` → baselined: no popups, no sound, no summary, row `changed` / `closed`; the poll after it → no transitions.
- **UT-117** (state): `apply_unseen` on a seen waiting PR → `changed=True`, `change={"code":"unseen"}`, section `changed`, `counts.changed=1`, `anyChanged=1`, no transition; two polls on the same data with every popup and sound on → no transitions, no popups, `sound=None`, still `unseen`; `seen` → not changed, section `waiting`, `pendingChange=None`.
- **UT-118** (state): `apply_unseen` on a needs-me item → stays in `needs_me` with its reasons and the changed flag; `seenAt` unchanged; the next poll → no transition, no sound.
- **UT-119** (state): after `unseen`, my own comment → implicit seen: `changed=False`, `pendingChange=None`, `seenFingerprint=fingerprint`, no transition. Checks `SUCCESS → FAILURE` instead → `change={"code":"checks","from":"passing","to":"failing"}`, still changed, no `became_changed`; `seen` clears it.
- **UT-120** (boundary): unknown id → returned as unknown; a merged item keeps `change=merged`; an existing `pendingChange` (`reopened`) is kept; a muted item marked unseen then unmuted → returns as `unseen` with no transition and no sound.
- **UT-108** (happy): one needs-me item with `changed=True` and one changed waiting item → `counts.changed=1` (section), `counts.anyChanged=2`.
- **UT-040** (happy): `counts` from visible items. 120 needs-me → `counts.needs_me=120` (the QML label caps at `99+`, see E2E-001).
- **UT-041** (state): needs-me item snoozed → `counts.needs_me` excludes it. `counts.snoozed=1`.
- **UT-042** (happy): output `items` ordered needs_me → changed → waiting. No empty-section placeholders in the data.
- **UT-043** (happy): two needs-me items, `ci_failing@17:00` and `review_requested@16:00` → `review_requested` first (severity before recency). Same reason → newer first.
- **UT-080** (happy): out-of-scope items → `counts.out_of_scope` equals their number. They never appear in transitions.

### View filters (Spec: `_uiux.md` Component plan, `contents/ui/filters.js`)

`filters.js` is a `.pragma library` file of pure functions with no Qt calls. It is tested with Qt Quick Test: `tests/qml/tst_filters.qml`, run by `/usr/lib/qt6/bin/qmltestrunner -input tests/qml`. The `checkout` helper lives in `contents/ui/command.js`, tested by `tests/qml/tst_command.qml`.

- **UT-060** (happy): filter `types=["issue"]` over 3 PRs and 2 issues → 2 visible, `hidden=3`.
- **UT-061** (happy): `sections=["needs_me"]` → per-section counts `{"needs_me":(2,2),"changed":(0,1),"waiting":(0,6)}`.
- **UT-062** (boundary): `repos=["acme"]` where all items are in `acme/*` → `hidden=0` (no banner).
- **UT-063** (happy): search `"RETRY"` matches title `"Add retry to uploader"`. `"#41"` matches number 41. `"alice"` matches author.
- **UT-064** (happy): checkout command for `kind=pr`, `repo="acme/api"`, `number=41`, host `github.com` → `gh pr checkout 41 -R acme/api`. For `kind=issue` → `None`.
- **UT-065** (happy): host `ghe.acme.io` → `gh pr checkout https://ghe.acme.io/acme/api/pull/41`.
- **UT-105** (happy): `labels.js` — `reasonText({code:"new_comment",login:"alice"})` → `"New comment by @alice"`; `changeText({code:"checks",from:"running",to:"failing"})` → `"CI: running → failing"`; `summaryTitle({kind:"coalesced",counts:{needs_me:5}})` → `"5 items need you"` (via `i18np`); unknown code → the code itself, never empty.
- **UT-106** (error): command builder — a custom sound path `/home/u/My Sounds/it's.oga` and an exclusion list are passed through `shq()`; the built command, split by a POSIX shell, yields exactly the original strings.
- **UT-121** (happy): `labels.js` — `seenToggleText(true)` → `"Mark seen"`, `seenToggleText(false)` → `"Mark as unseen"`, `changeLine({code:"unseen"})` → `"Marked as unseen"` (no `Changed:` prefix); command builder — `actCommand(…, "unseen", ["PR_a", "I_b'c $(x)"])` splits back to `… unseen PR_a "I_b'c $(x)"`; an unknown verb builds `""`.
- **UT-123** (happy): `Filters.sorted(items, order)` over 2 needs-me, 1 changed and 4 waiting items → sections stay `needs_me → changed → waiting` for every order; *priority* keeps the snapshot order; *recent* / *oldest* order by `updatedAt` with a missing time last; *repo* is case-insensitive (`Acme/api` < `acme/web`), then most recent; *created* orders by `createdAt` descending, ties by number descending, missing last. An unknown order reads as `priority`; `apply(…, "recent")` sorts the visible list and leaves the input untouched. `labels.js` — `sortText()` for the five orders, `sortButtonText("oldest")` → `"Sort: Waiting longest"`.
- **UT-107** (ordering): `shouldApply(lastSeq=318, snapshotSeq=317)` → `false`; `319` → `true`; first snapshot (`lastSeq=-1`) → `true`.

### Poller scheduling and rate limits (Spec: System Architecture › Poller; Business Rules › Polling and limits)

- **UT-081** (happy): `plan_tick(state, now, settings)` — last full 100 s ago, notifications due, 304 → `run_full=False`. 200 with a thread `updated_at` after the last full → `run_full=True`.
- **UT-116** (happy): `relevant_threads` — state tracks `Acme/API#41`. A `mention` on untracked `compozy/compozy#99` → dropped and `plan_tick` runs no full; `subscribed`, `ci_activity`, `state_change`, `comment`, `team_mention` on it → dropped; `review_requested`, `author`, `assign` → kept and `early=True`; a `mention` on the tracked `acme/api/pulls/41` (or `issues/41`) → kept; `pulls/410`, a thread without subject, `None` → dropped. `team_mention` stays dropped with `include_team_requests=True`; `assign` is dropped with `include_assigned=False`. `subscribed` threads on a team-requested out-of-scope PR (default settings), a muted PR and a PR of an excluded repo → dropped (the team PR is kept once `include_team_requests=True`); a `subscribed` thread on an out-of-scope draft (`include_drafts=False`) → kept, but not on a draft that is also excluded.
- **UT-082** (boundary): last full 59 s ago, notifications 200 with new activity → `run_full=False` (60 s minimum gap). At 60 s → `True`.
- **UT-083** (error): notifications 404 → warning `notifications_unavailable`. Full runs only on `full_interval`.
- **UT-084** (boundary): `rate.remaining=499` → `rate.mode="low_budget"`, effective full interval `max(180,600)=600` until `resetAt`. At `remaining=500` → normal.
- **UT-085** (state): `remaining=0`, `now<resetAt` → no GraphQL, even with `force=True`. `error.code="rate_limited"`, `retryAt=resetAt`.
- **UT-086** (state): secondary limit with `Retry-After: 120` → `backoffUntil=now+120`, interval override `360`. A second hit → `720`. Capped at `1800`. A success clears the override.
- **UT-087** (boundary): settings `{"fullInterval":30,"notificationsInterval":5}` → clamped to `120` and `60`. Notifications interval `max(setting, X-Poll-Interval)`.

### gh client (Spec: Integration Points)

- **UT-090** (happy): `active_login("github.com")` with the fake answering `gh auth status --active --hostname github.com --json hosts` → `"octocat"`. No `graphql` call is made.
- **UT-091** (error): stderr `"You are not logged into any GitHub hosts. To log in, run: gh auth login"`, exit 4 → `GhError(code="gh_unauthenticated")`.
- **UT-092** (boundary): `issueCount=260`, 50 per page → follows `after` cursors until 200 nodes, then returns `truncated={"relation":"authored","shown":200,"total":260}`.
- **UT-093** (error): `RADAR_GH=/nonexistent` → `GhError("gh_missing")`.
- **UT-094** (error): stderr `"dial tcp: lookup api.github.com: no such host"` → `offline`. A subprocess timeout at 20 s → `offline`.
- **UT-095** (error): `HTTP/2.0 403` with `Retry-After: 60` and body `"You have exceeded a secondary rate limit"` → `secondary_rate_limit`, `retry_after=60`.
- **UT-096** (error): GraphQL `{"errors":[{"message":"Something went wrong"}]}` → `api_error`, message `"Something went wrong"`.
- **UT-097** (happy): `notifications_since(etag='W/"abc"')` where the fake prints `HTTP/2.0 304 Not Modified` and exits 1 → returns `(304, 'W/"abc"', [], 60)` and does not raise.
- **UT-109** (happy): the GraphQL invocation uses `-F query=@<file>` (never `-f query=@…`).
- **UT-110** (error): `/notifications` HTTP 403 with `Retry-After: 60` → `secondary_rate_limit`; HTTP 403 without it and without the secondary-limit text → warning `notifications_unavailable`.

### StateStore (Spec: Safety Invariants 1, 4)

- **UT-070** (error): state file containing `{not json` → moved to `*.corrupt-<ts>`. `load()` returns an empty state, warning `state_reset`.
- **UT-071** (state): login changes from `octocat` to `alice` → a different file `github.com-alice.json`. `github.com-octocat.json` is untouched.
- **UT-072** (concurrency): two processes run `with store.locked(): read; sleep 0.2; write counter+1` → the final counter is 2.
- **UT-073** (error): a crash between the temp-file write and `os.replace` (simulated) → the original file is intact.
- **UT-104** (concurrency): `merge_poll(fresh_state, fetched)` — between phase 1 and phase 3 an `act seen` wrote `seenFingerprint`/`seenAt` and an `act snooze` wrote `snooze` → the merged state keeps both user fields and takes only `node`, fingerprints, rate and ETag from the fetch.

## Integration Tests

All of these run `python3 contents/code/radar.py …` as a subprocess with `RADAR_GH=tests/fake_gh.py`, a temp `RADAR_STATE_DIR` and a fixed `RADAR_NOW`.

- **IT-001**: first `poll --instance 42 --settings '{}'` with fixture `scenario_mixed` (2 needs-me, 1 changed-capable, 6 waiting) → exit 0; JSON `events.baseline=true`, `counts.needs_me=2`, `items[0].reasons=[{"code":"review_requested"}]`; every item carries `createdAt` (from the fixture) and `rate.lastCost` stays the recorded 14 (a scalar adds no query cost).
- **IT-002**: baseline poll, then a poll with fixture `scenario_rerequest` (a PR moves from `reviewed` to `direct`) → `events.popups[0].reason.code="review_requested"`, `events.sound="needs_me"`.
- **IT-003**: the third poll 60 s later, where the fake serves `304` for notifications and the full query is not due → `source="cache"`, `notifications="304"`, `events.popups=[]`, and the fake's call log has no `graphql` invocation.
- **IT-004**: a tracked PR is absent from the search, and the `nodes` fixture returns `MERGED` → the item is in `items` with `terminal="MERGED"`. Then `act seen <id>` → the item is gone from the output. A second absent id with `nodes` → `null` is gone without a transition.
- **IT-005**: write a garbage state file → `poll` → exit 0, `events.baseline=true`, a `*.corrupt-*` file exists. Then set `RADAR_NOW` 45 min later with changes → `events.summary.kind="catch_up"`.
- **IT-006**: `act seen PR_kwDOAbc777` → output `items` entry `changed=false`. The state file has `seenFingerprint` equal to `fingerprint`.
- **IT-007**: `act seen-all --except PR_kwDOAbc123` → only that item keeps `changed=true`.
- **IT-027**: after a baseline with every popup and sound on, `act unseen <waiting id> <needs-me id>` → both `changed=true`, the waiting one `change={"code":"unseen"}` in section `changed`, the needs-me one stays in `needs_me`; `counts.anyChanged=2`; no events; the state has `pendingChange={"code":"unseen"}` and `changed` in `notified`. Two full polls on the same data → no popups, no summary, `sound=null`, still `unseen`. `act seen` → not changed, `pendingChange=null`. Unknown id → `warnings=["unknown_item"]`; no id → exit 2.
- **IT-008**: `act snooze <id> --for 1h` → absent from `items`, present in `silenced.snoozed`. A poll at `RADAR_NOW+1h` → visible again, `change.code="snooze_ended"`. `act mute <id>` → in `silenced.muted`. `act unmute <id>` → visible.
- **IT-009**: fake in mode `offline` after a good poll → exit 0, `ok=false`, `error.code="offline"`, `items` equal to the previous items, `counts` preserved. Fake in mode `unauth` → `error.code="gh_unauthenticated"` and `message` contains `github.com`.
- **IT-028**: `radar.py list-sounds` with a temp `XDG_DATA_HOME`/`XDG_DATA_DIRS`/`XDG_CONFIG_HOME` → exit 0, keys `theme`, `themes`, `folder`, `sounds`; 5 deduplicated sounds, each `{id, theme, file, source}`.
- **IT-010**: `check-sound --event message-attention` with PATH holding a fake `canberra-gtk-play` → `available=true`. With PATH lacking it → `available=false`. `--file /nope.oga` → `fileOk=false`.
- **IT-011**: `RADAR_DND=1` with a needs-me transition → popups present, `sound=null`, `dnd=true`. Unset `RADAR_DND` with `qdbus6` absent from PATH → `dnd=false`.
- **IT-012**: poll as `octocat` (fake `gh auth status`), then the fake switches to `alice` → the second poll has `events.baseline=true`, `account="alice"`, and both `github.com-octocat-42.json` and `github.com-alice-42.json` exist.
- **IT-013**: `--settings '{"includeTeamRequests":false,"excludedRepos":["acme/legacy"]}'` → no team-only item in `items`. The fake's received GraphQL query contains `-repo:acme/legacy`. `counts.out_of_scope` ≥ 1.
- **IT-014**: `--host ghe.acme.io` → every fake invocation carries `--hostname ghe.acme.io`. The state file is named `ghe.acme.io-octocat-42.json`.
- **IT-015**: the fake returns 404 for notifications → `warnings=["notifications_unavailable"]`, `notifications="unavailable"`. The full query still runs on schedule.
- **IT-016**: fixture `scenario_260_authored` → `truncated=[{"relation":"authored","shown":200,"total":260}]`, with 4 GraphQL pages for that alias.
- **IT-017**: fixture `rateLimit.remaining=420` → `rate.mode="low_budget"`, and `nextPollAt` is at least 600 s after the full run. Fake in mode `secondary` (`Retry-After: 90`) → `error.code="secondary_rate_limit"`, `retryAt=now+90`.
- **IT-018**: `poll --dry-run` twice → the state directory stays empty and `events` is empty both times.
- **IT-019**: `state` after one poll → JSON with `schema=1` and an `items` key per tracked id.
- **IT-020**: `act reset` → `{"ok":true,"reset":"github.com-octocat-42"}`, the file is removed, and the next poll is a baseline.
- **IT-021**: launch 3 `poll` processes concurrently for one instance → all exit 0, the state file parses, `seq` values are distinct, and exactly one emits the needs-me popup for a new transition.
- **IT-022**: start `poll` with fixture `slow` (10 s); after 2 s run `act seen <id>` → `act` returns in under 1 s; when the poll finishes, its snapshot and the state still show the item seen.
- **IT-023**: fixture `slow` (40 s) → `poll` returns after about 25 s (deadline) with `error.code="offline"` and the cached items.
- **IT-024**: after a `graphql` poll, run a `cache` tick and `act seen` on another id → for every item, the keys and values of the item objects equal the `graphql` snapshot's, apart from `changed`/`change`/seen-derived reasons.
- **IT-026**: after a baseline, a poll 60 s later with fixture `scenario_mention_untracked` (notifications 200, one `mention` thread on `compozy/compozy#99`) → `source="cache"`, `notifications="200"`, `nextPollAt` = the next check (18:02), no `activityAt`, a single GraphQL call overall. The same poll with `scenario_activity_tracked` (`subscribed` on tracked `acme/api#41`) or `scenario_request_untracked` (`review_requested` on `acme/new#1`) or `scenario_activity_draft` (`subscribed` on the hidden draft `octocat/dotfiles#11`) → `source="graphql"`. With `excludedRepos=["acme/cli"]` and `PR_kwDOAbc777` muted, `scenario_activity_silenced` (`subscribed` on the team-requested out-of-scope `acme/api#60`, the muted `octocat/dotfiles#9` and the excluded `acme/cli#7`) → `source="cache"`, no `activityAt`.
- **IT-025**: polls for `--instance 1` and `--instance 2` with different `--settings` (one includes team requests) alternate 4 times on the same account → two state files; each instance emits its own transitions once and never repeats one.

## End-to-End Tests

These are manual, scripted checklists run with the kde-widgets plugin. "Fixture preview" means `RADAR_GH=$PWD/tests/fake_gh.py RADAR_FAKE_SCENARIO=<name> pw preview com.jilles.reviewradar`.

### Glance and list (US-001–US-006, US-030)

- **E2E-001**: `pw apply` with the real account →
  - the panel icon shows the badge with the needs-me count;
  - the dot appears if anything changed, and the ring if anything is waiting;
  - the tooltip reads "N need you · N changed · N waiting" and "Updated …";
  - clicking opens the popup with the sections in order and the footer `@login · github.com`.
  - Fixture preview `scenario_120_needs` → the badge reads `99+`.
- **E2E-002**: fixture preview `scenario_long_text` at `--size 460x700` and at 1600 px tall →
  - titles wrap to 2 lines with an ellipsis, and the tooltip shows the full title;
  - `<b>x</b> **y**` is shown literally;
  - long repos are middle-elided;
  - there is no horizontal scrollbar;
  - the list scrolls vertically while the header and banners stay pinned;
  - on the real left vertical panel, the popup opens fully on screen next to the icon and the badge plus dot stay inside the icon.
- **E2E-003**: fixture preview stepping `scenario_step1` → `scenario_step2` (needs-me 1→2) → the icon pulses once. With System Settings → Animation speed set to Instant and the step repeated → no pulse. A fresh state directory (baseline) → no pulse.

### Act on items (US-007–US-009, US-026–US-029)

- **E2E-004**:
  - Click a needs-me row → the browser opens the URL and the row leaves *Needs me* or loses its dot.
  - Space on a changed row → its dot clears and the icon's dot updates without waiting for a poll.
  - Row menu on a seen row → *Mark as unseen* → the row shows the dot and "Marked as unseen", the icon dot appears, and no notification or sound follows; *Mark seen* on it clears it.
  - With nothing changed, *Mark all as seen* is disabled and shows the tooltip "Nothing to mark".
- **E2E-012**:
  - Row menu → Snooze 1 hour → the row disappears and the footer shows "1 snoozed".
  - Copy link → clipboard holds the URL (`wl-paste` matches) and "Link copied" shows.
  - On a PR, Copy checkout command → `gh pr checkout 41 -R acme/api`.
  - On an issue → the item is absent from the menu.
  - Mute → the row disappears. Settings → Muted lists it, and Unmute restores it.

### Filters (US-022–US-025)

- **E2E-005**: fixture preview `scenario_mixed`:
  - Filter Type=Issues → only issues show, the banner reads "N hidden by filters · Clear", and the section counts read `visible/total`.
  - Restart the viewer → the filter is still applied.
  - Sort button → *Repository (A–Z)* → rows reorder inside each section only, the item is checked, the tooltip reads "Sort: Repository (A–Z)"; after a restart the order is kept.
  - Clear → everything shows and the banner is gone.
  - Type `retry` → matching rows only. Close and reopen the popup → the search is empty.
  - Filter Repo=acme where all items are acme → no banner, and the filter button shows its active dot.
  - Saved repo `old/repo` → shown greyed with "(no items)".
  - With a filter active, Mark all as seen → hidden items keep their changed state.
  - A filter that matches nothing → the "No items match your filters" placeholder.

### States and resilience (US-031–US-033)

- **E2E-006**:
  - `RADAR_GH=/nonexistent` → "GitHub CLI not found".
  - Fixture `unauth` → "Not signed in to GitHub" with a copyable command.
  - Empty fixture → "All clear".
  - A slow fixture (5 s) → "Checking GitHub…" with a busy indicator.
- **E2E-007**:
  - Fixture `offline` after a good poll → the list stays, the banner reads "Offline — showing data from HH:MM", and the icon is dimmed with its badge kept.
  - Fixture `rate_exhausted` → the banner reads "GitHub rate limit reached — resumes at HH:MM" and refresh is disabled with a tooltip.
  - Fixture `crash` (fake makes `radar.py` exit 1) → the banner reads "Review Radar backend failed — see logs" and the previous list stays.
- **E2E-013**: on the real account, run `pw apply`, keep the widget idle 10 min, and compare `gh api rate_limit --jq .resources.graphql.used` before and after → about 85 points at most (3–4 full runs of ~21), with no growth from 304 ticks.
- **E2E-014**: fixture `slow` (the fake sleeps 40 s) with `notificationsInterval=60` and repeated middle-clicks → `ps` shows at most one `radar.py poll` process for the instance at any time; after about 25 s the backend returns an `offline` error snapshot, so the 45 s watchdog never fires.

### Notifications and sound (US-017–US-020)

- **E2E-009**: real panel with fixture `scenario_rerequest` stepped (needs `pw apply` with `RADAR_GH`, `RADAR_FAKE_SCENARIO` and a temporary `RADAR_STATE_DIR` exported in the plasmashell environment via `systemctl --user set-environment`; all three unset and plasmashell restarted afterwards, so no fixture state lands in the real state directory):
  - a KDE notification "Review requested" with an *Open* button appears and the `message-attention` sound plays;
  - *Open* opens the URL and the row leaves *Needs me*.
  - Turn DND on and repeat → no sound, and the notification is in history.
- **E2E-010**: Settings → Notifications:
  - Test for each class plays its sound.
  - The source list shows the installed theme sounds (dozens on a stock Plasma: Ocean plus freedesktop), and picking one then Test plays it.
  - Custom file… → the dialog opens in the sound theme folder (`/usr/share/sounds/ocean/stereo`); pick a file → Test plays it.
  - Rename the file → "File not found", and Test plays the default.
  - With PATH lacking `canberra-gtk-play` (viewer started with a reduced PATH) → the controls are disabled with "Install libcanberra to enable sounds".
- **E2E-011**:
  - Settings → Scope: add `acme legacy` → inline "Use owner or owner/repo"; add `acme/legacy` → accepted.
  - Settings → General: full interval spin box limited to 120–3600, with the hint "≈ 280 API points per hour" at 180 (before the first full run).
  - Hand-edit the config to `fullInterval=30` → the backend clamps it (snapshot `nextPollAt` ≥ 120 s after a full run).
- **E2E-008**: switch the global theme Breeze Dark ↔ Breeze Light with the popup open → the dot, ring, chips and banners recolor at once. `pw screenshots` captures both themes for the README.
