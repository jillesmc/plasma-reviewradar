---
round: 1
readiness: BLOCKED
reviewer_runtime: claude
reviewer_model: claude-opus-5-5
generated_at: 2026-12-23T19:36:59Z
---

# Summary

The spec is thorough and well cross-referenced. The product scope, the hybrid polling rationale and the two filter levels are sound. Most platform facts check out on this machine: QML modules, icons, sounds, the notifyrc event, the DND property, and a free 304 that makes `gh` exit 1.

Six blockers prevent approval:

- **Seen semantics (B-001):** the fingerprint includes derived reasons, so mark seen does not clear `changed`.
- **Concurrency (B-002):** the poll/act lock scope, the watchdog and result ordering are unsound.
- **Data model vs. contract (B-003):** the persisted state cannot produce the documented cache, act and error snapshots.
- **Project rules (B-004):** the backend emits user-facing English text and locale-formatted times, which the plasma-widget rules forbid.
- **Multi-instance and scope changes (B-005):** shared state combined with per-instance settings breaks no-duplicate notifications, and scope widening has no data path.
- **Search flapping (B-006):** search flapping or the 200 cap deletes entries and re-announces them.

The 16 nits are low-cost fixes. N-001, a wrong `gh` flag, and N-003, the S1+S2 polling budget, are worth fixing in the same pass.

# Blockers

## B-001: Marking an item seen makes it "changed" again on the next poll
- Section: `_spec.md` › Business Rules › Status and reasons (`Changed` bullet), Data Models (`seenFingerprint`, `seenAt`); `_user_stories.md` US-007.AC-2, US-008.AC-1, US-009.AC-2; `_tests.md` UT-024
- Issue: The fingerprint covers "status, sorted reasons, …", and `act seen` stores `seenFingerprint = current`. But two reasons, `new_comment` and `assigned`, depend on `seenAt`, and so does the status they produce. Take an item in *Needs me · New comment by @alice*. `act seen` stores the fingerprint that was computed with `new_comment` in its reasons and status `needs_me`. On the next poll, `classify` runs with the new `seenAt` and drops `new_comment`; the item may also fall to `waiting/awaiting_author`. The new fingerprint now differs from `seenFingerprint`, so `changed = true` again. The item moves to *Changed*, a `became_changed` transition fires, and the changed sound plays (`soundChanged` defaults to on). `assigned` behaves the same way. UT-024 only checks that `new_comment` is dropped. It never checks `changed` after the next poll, so the suite would not catch this.
- Rationale: The core acknowledgement loop does not work for the most common needs-me reason: open, mark seen and mark all seen fail their acceptance criteria. Every acknowledgement of a comment also produces a spurious sound, which goes against the "honest about state" goal. The technical design contradicts the stories.
- Suggested fix: Compute the fingerprint only from GitHub facts: `reviewDecision`, checks, `mergeable`, draft, `state`, latest comment or review author and timestamp, and the requested-reviewer set. Leave out the derived `status`/`reasons`, or at least every reason that depends on `seenAt` or on settings. If status must stay in the fingerprint, `act seen` must reclassify with `seenAt = now` before it stores `seenFingerprint`, which needs the persisted inputs from B-003. Add a UT: a `new_comment` item, then `seen`, then a poll on identical data gives `changed=false`, no transitions and `sound=null`. Add the same test for `assigned`.

## B-002: The poll/act lock scope, the 30 s watchdog and result ordering are unsound
- Section: `_spec.md` › System Architecture (Poller steps 1–6, GhClient 20 s timeout, Ticker), Safety Invariants 1–3; `_user_stories.md` US-008.AC-2; `_tests.md` IT-021, E2E-014
- Issue: The Poller locks the state at step 1 and writes at step 5. Every `gh` call happens in between: viewer, notifications, the GraphQL search with up to 4 pages per alias (UT-092/IT-016) and `nodes(ids:)`, each with a 20 s timeout. There are two ways to read this, and both are broken. (a) If the lock is held across the network calls, which is what Invariant 1's "every read-modify-write under flock" implies, then an `act seen` from a row click or a notification's *Open* waits on `flock` for the whole poll, possibly tens of seconds. US-008.AC-2 ("update immediately") fails. (b) If the lock is not held across the network calls, the poll's write overwrites the `seenFingerprint`/`snooze`/`muted` that `act` wrote in the meantime, and the update is lost. Separately, a legitimate poll can run longer than the 30 s QML watchdog (Invariant 2), since a few 20 s timeouts add up. The watchdog then clears single-flight while the process still runs. The executable engine keys sources by command string, so the next command (for example with `--force`, or with different `--settings`) starts a second process, which breaks Invariant 2. When the first process finishes, its stdout reaches `onNewData` after a newer snapshot and overwrites it. Its `events` were already persisted as `notified` (Invariant 3), so they are either shown late or dropped for good. The spec does not say which.
- Rationale: These are unsound concurrency and under-specified safety invariants, both on the hot path: every tick and every click.
- Suggested fix: Define a two-phase poll. Phase 1, under the lock: read state and `plan_tick`. Then fetch with the lock released. Phase 2, under the lock: re-read the state, merge only the GitHub-derived fields, compute transitions against the state just re-read (so `seen`, `snooze` and `mute` written by `act` survive), then write. Give the backend an overall deadline, for example 25 s total, enforced across all `gh` calls, and set the QML watchdog clearly above it (for example 45 s). Put a monotonic `seq` (or `fetchedAt`) in every snapshot, and have QML ignore results older than the last one it applied. State the delivery semantics explicitly: at most once, because popups persisted as `notified` can be lost if QML discards the output. Add tests: an `act seen` issued while a slow poll is in flight is preserved; a poll that outlives the watchdog yields neither a second process nor a stale overwrite.

## B-003: The persisted state cannot produce the snapshot contract for cache, act and error snapshots
- Section: `_spec.md` › Data Models (state `items.<id>`); `_dx.md` › `poll` (cached tick, error snapshot), `act` ("same snapshot shape as `poll`")
- Issue: `act`, cache ticks (`source: "cache"`) and error snapshots must print the full item shape from state alone, without any network call. That shape includes `author`, `isDraft`, `state`, `teams`, `relations`, `reasons`/`reasonLabels` (with the login in "New comment by @login"), `changed`, `change` and `updatedAt`. The state schema keeps only `snapshot {kind, repo, number, title, url}`, a partial `facts` map, `status`, `reasons`, `relations` and the fingerprints. There is no `author`, `updatedAt`, `isDraft`, team slugs or latest-comment author. `act seen` must also recompute reasons (dropping `new_comment`/`assigned`) and `changed`, and `classify` is only defined over `RawResult`.
- Rationale: The technical design contradicts the DX surface contract: the documented cache, act and error snapshots cannot be built. Implementers will invent incompatible workarounds, such as refetching inside `act` or printing partial items, and B-001's fix depends on this.
- Suggested fix: Persist, per item, the normalized classifier input: a `node` object with every field `classify` reads, including author typename and login, `updatedAt`, draft, team requests and the latest comment and review. Define `classify` over that normalized node so that `poll` and `act` share one code path. Add an IT that compares the item fields of a `graphql` snapshot with the following `cache` and `act seen` snapshots: same keys, same values, apart from seen-derived fields.

## B-004: The backend returns user-facing English text and locale-formatted times (project rule violation)
- Section: `_dx.md` › `poll` field notes (`reasonLabels`, `change`, `events.popups[].title/body`, `events.summary`), Errors (`error.message` "Offline — showing data from 14:02", "resumes at 18:40"), Reason codes; `_uiux.md` › Design constraints › Copy ("Reason and change wording comes only from the backend"); `_spec.md` › Business Rules › Notifications (summary texts)
- Issue: The project rules say: "Backends return raw data as JSON. They never decide colors, fonts or formatting" (SKILL.md, Non-negotiable rules). They also say a backend "never returns … locale-formatted strings. QML formats with `Qt.locale()`" (references/backend.md, Contract 4), "Don't format in the backend" (references/theming.md, Locale and text) and "All user text goes through `i18n()`/`i18np()`". The spec has the backend produce display labels, change sentences, notification titles and bodies, plural summaries ("5 items need you", "2 need you, 3 changed", which bypass `i18np`) and error messages with wall-clock times formatted in Python. `_uiux.md` makes this the explicit single source of truth.
- Rationale: This violates the project's rules, which are listed as non-negotiable. It also blocks translation and locale-correct times. A `14:02` formatted in Python ignores the user's 12/24 h locale.
- Suggested fix: Have the backend emit codes and parameters only: `reasons: [{code, login?, team?}]`, `change: {code, field?, from?, to?, login?}`, `error: {code, cachedAt, retryAt, detail}`, `summary: {kind: "coalesced"|"catch_up", counts: {...}, itemIds}`, and `popups: [{itemId, reason: {...}}]`. Map them to text in one pure `contents/ui/labels.js` using `i18n`/`i18np`, and format times with `Qt.locale()`. Cover it with qmltestrunner UTs, which keeps the single source of truth on the QML side. Update the `_uiux.md` Copy rule, the `_dx.md` examples and UT-031/032/033/050.

## B-005: Shared per-account state with per-instance settings causes flip-flop and repeat notifications; scope widening cannot be detected
- Section: `_spec.md` › Executive Summary ("two instances … cannot corrupt it"), Config Lifecycle ("The backend stores no settings"), Account, Data Models; ADR-002 Consequences ("Instances share state safely"); `_user_stories.md` US-022.EC-2; `_tests.md` UT-051
- Issue: State is keyed by `host+login`, but settings are per applet instance and are passed on every call. Take two instances for the same account (panel plus desktop, or two panels) with different scope or `botsAsHumans`. They classify the same items differently and write `status`, `reasons` and `fingerprint` into the same entry on alternate ticks. Each instance's `notified` key is "cleared when its condition stops holding" by the other instance, then emitted again. Popups and sounds repeat on every alternation, which breaks "No duplicates" and Invariant 3. `changed` flips as well. Even with a single instance, US-022.EC-2 and UT-051 ("newly in-scope items enter as baseline") require knowing the previous scope, yet the backend stores no settings and the schema has no field for it. Today a scope change would announce every newly in-scope item as "New", with popups.
- Rationale: This is an under-specified safety invariant (multi-instance safety is claimed but does not hold) plus a required behavior with no data path. That is a contradiction inside the technical design.
- Suggested fix: Store a `scopeHash` (and the scope settings) in state. On change, treat ids that were not previously in scope as baseline. Then choose and document one of these: (a) split the state into a shared GitHub cache (`host-login`) and per-instance view state (seen, notified, snooze, mute) keyed by `Plasmoid.id`, passed as `--instance`; or (b) keep one state file but keep classification results and `notified` per settings hash, and document that only one instance per account is supported. Add a test with two settings sets alternating on the same state, asserting no repeated transitions.

## B-006: Search flapping and the 200 cap delete entries, then re-announce the same items
- Section: `_spec.md` › Business Rules › Closed or merged lifecycle ("still open but no relation … dropped silently"), Known Risks (pagination cap 200), No duplicates; `_tests.md` UT-028
- Issue: An item absent from every search whose node lookup reports `OPEN` is deleted, along with its `notified`, `seenFingerprint` and snooze data. GitHub search is index-backed and eventually consistent. An item can drop out of one response and come back, for example right after an edit or under search timeouts. Items around the 200-per-set cap also move in and out as `updatedAt` ordering shifts. When the item returns, it is "New": `changed = true` and `entered_needs_me` fire again, with a popup and a sound. Its snooze or mute is lost too, unless it was muted and so retained, which the rule does not say.
- Rationale: The spec's stated guarantee, "a transition is notified at most once", and Safety Invariant 3 have a concrete violation path under normal API behavior. Silently losing snooze state also violates US-026.
- Suggested fix: Do not infer "no relation" from absence alone. Fetch `reviewRequests`, `assignees`, `author` and `state` in the node lookup and decide the relation from them. Keep a tombstone (`orphanSince`) that preserves `seenFingerprint`, `notified`, `snooze` and `muted` for N polls or days before deleting. Skip absence processing entirely for relations reported in `truncated`. Add a UT: an item absent for one poll, then present again, yields no transition and keeps its snooze.

# Nits

## N-001: `gh api graphql -f query=@<file>` sends the literal string
- Section: `_spec.md` › System Architecture › GhClient
- Issue: `-f/--raw-field` does not read `@file`. Only `-F/--field` does (`gh api --help`), so the query sent would be the literal text `@/path`.
- Suggested fix: Use `gh api graphql -F query=@<file>`, or `-f query=<inline text>`.

## N-002: A per-tick `viewer` GraphQL call breaks the "304 ticks are free" claim
- Section: `_spec.md` › GhClient (`viewer`), Account; `_tests.md` E2E-013 ("no growth from 304 ticks")
- Issue: The state file is chosen by login, so every tick must know the active login. If it comes from GraphQL `viewer`, every 60 s tick costs 1 point (about 60/h), and E2E-013 fails.
- Suggested fix: Read the login with `gh auth status --active --hostname <host> --json hosts` (verified locally; no GraphQL cost), and check `viewer` only on full runs.

## N-003: The S1+S2 "earliest outcome" has no scheduling, so it runs the full query every 60 s
- Section: `_slices.md` (S1, S2, "Earliest useful outcome"); `_spec.md` › Ticker
- Issue: `plan_tick`, `nextPollAt` and the 60 s minimum gap all land in S3. Without them, the S2 Ticker (every `notificationsInterval`) runs a full query on every tick, about 840 points/h, not "every 3 min".
- Suggested fix: Move a minimal `fullInterval` gate (skip unless `now − full.lastRunAt ≥ fullInterval`) into S1, or have the S2 Ticker use `fullInterval` until S3 lands.

## N-004: The budget figures assume 12 points per query; a dry-run measured 14
- Section: `_spec.md` › Polling and limits (Budget); `_uiux.md` S11 hint `≈ round(12 × 3600 / fullInterval)`
- Issue: A `rateLimit(dryRun: true)` on a representative six-search query with the fields the classifier needs returned `cost: 14`. Extra pages and `nodes()` add to that.
- Suggested fix: Base the S11 hint and footer on the snapshot's `rate.lastCost`, falling back to 14, and restate the hourly figures.

## N-005: The exit-0-on-error contract deviates from references/backend.md without saying so
- Section: `_spec.md` › API Endpoints; `_dx.md` Exit codes
- Issue: backend.md Contract 3 says "Failures write a message to stderr and exit non-zero". The spec deliberately exits 0 with an error snapshot.
- Suggested fix: Record this as an explicit, justified deviation in ADR-002, so that `pw` users and reviewers do not flag it.

## N-006: Shell quoting of interpolated arguments is not specified
- Section: `_spec.md` › Backend source, Config Lifecycle (`--settings` JSON), SoundPlayer (`-f <file>`)
- Issue: references/backend.md requires quoting every interpolated value (`shq`). `--settings` carries user strings (repos, bot logins, file paths), and custom sound paths can contain spaces or quotes.
- Suggested fix: State that every argument goes through `shq()`. Add a qmltestrunner UT for the command builder with a path that contains `'` and spaces.

## N-007: The QML import list omits modules the UI map relies on
- Section: `_spec.md` › Architectural Boundaries (import list) vs `_uiux.md` S1 (`QtQuick.Shapes` ring), S13 (`FileDialog`), S5 (`Screen.height`)
- Issue: `QtQuick.Shapes`, `QtQuick.Dialogs` and `QtQuick.Window` are used but not listed. They do exist under `/usr/lib/qt6/qml`.
- Suggested fix: Add them to the allowed-imports list.

## N-008: `RADAR_FAKE_SCENARIO` is used but not documented
- Section: `_tests.md` › End-to-End Tests; `_dx.md` › Test hooks
- Issue: The E2E fixture previews depend on `RADAR_FAKE_SCENARIO`, but the DX hooks table does not list it.
- Suggested fix: Add it to the `_dx.md` table, along with the fake's modes (`offline`, `unauth`, `secondary`, `slow`, `crash`).

## N-009: Test ownership overlaps between S1 and S5
- Section: `_slices.md` S1 and S5 Spec refs
- Issue: UT-045, UT-046 and UT-080 (scope) are listed in both S1 and S5, while the scope behavior is S5's.
- Suggested fix: Give each test to exactly one slice. Keep only query building (UT-046 without exclusions) in S1.

## N-010: The 10 s manual-refresh minimum has no persisted field
- Section: `_dx.md` `poll --force`; `_spec.md` Data Models
- Issue: The backend is told to enforce the 10 s minimum, but the state has no `lastManualAt`.
- Suggested fix: Add `full.lastManualAt` to the schema, or enforce the minimum only in QML and say so.

## N-011: The catch-up rule fires on self-imposed backoff
- Section: `_spec.md` › Notifications and sound › Catch-up
- Issue: The `max(3 × fullInterval, 10 min)` threshold is crossed by the widget's own low-budget (≥ 600 s), secondary-backoff (up to 30 min) or exhausted (until `resetAt`) gaps, which produces a false "While you were away".
- Suggested fix: Compare against the effective interval in force, or against the time since the last tick *attempt*, not the last success.

## N-012: The catch-up and coalesced summaries ignore `notify*` settings
- Section: `_spec.md` › Notifications and sound; `_dx.md` `events.summary`
- Issue: It is not defined whether the summary counts or shows classes whose popups are disabled, or whether it appears when `notifyNeedsMe=false`.
- Suggested fix: State that summaries include only classes with popups enabled, and that the sound follows the existing priority rules.

## N-013: The `counts.changed` semantics are ambiguous
- Section: `_dx.md` `counts`; `_user_stories.md` US-002.AC-1, US-004.AC-1
- Issue: The dot fires for any visible changed item, including needs-me rows, but `counts.changed` reads like the *Changed* section count.
- Suggested fix: Define `counts.changed` as the section count, and add `counts.anyChanged` (or `changedTotal`) for the dot and the mark-all enablement.

## N-014: Lock semantics for `reset` and the state directory location
- Section: `_dx.md` `act reset`, `state`; `_spec.md` Data Models
- Issue: `reset` can race an in-flight poll, which then rewrites the file it deleted. The state directory is hardcoded to `~/.local/state` instead of `$XDG_STATE_HOME`.
- Suggested fix: Make `reset` take the exclusive lock, and resolve the directory as `${XDG_STATE_HOME:-~/.local/state}/reviewradar`.

## N-015: Error-mapping precedence for HTTP 403 is undefined
- Section: `_spec.md` › Integration Points
- Issue: A 403 from `/notifications` maps to `notifications_unavailable`, but a 403 can also mean `secondary_rate_limit`.
- Suggested fix: Check `Retry-After` or the "secondary rate limit" text first, and fall back to `notifications_unavailable` only when neither is present.

## N-016: E2E-009 can write fake-account state into the real state directory
- Section: `_tests.md` E2E-009
- Issue: The test exports `RADAR_GH` into the session but not `RADAR_STATE_DIR`, so fixture data persists under the real `~/.local/state/reviewradar/`.
- Suggested fix: Also export a temporary `RADAR_STATE_DIR`, and unset both afterwards.

# Evidence

Verified live on this machine (read-only):

- `/usr/lib/qt6/qml/org/kde/plasma/workspace/components/BadgeOverlay.qml` exists.
- `org.kde.notification` exports `Notification`, `NotificationAction`, `NotificationReplyAction` and `NotificationPermission` (knotificationqmlplugin.qmltypes).
- `org.kde.kquickcontrolsaddons/Clipboard 2.0` is exported.
- `PlasmaExtras` provides `SearchField`, `PlaceholderMessage`, `Menu` and `MenuItem`. `PlasmaComponents` provides `BusyIndicator`.
- `QtQuick/Shapes` and `QtQuick/Dialogs` are present.
- These Breeze icons exist: `vcs-merge`, `vcs-merge-request`, `data-information`, `dialog-cancel`, `overflow-menu`, `view-filter`, `checkmark`, `dialog-password`, `dialog-warning`, `dialog-error`, `configure`, `view-refresh`.
- `/usr/share/knotifications6/plasma_workspace.notifyrc` `[Event/notification]` has `Action=Popup`, with no sound (supports ADR-004).
- These sounds exist: `ocean/stereo/message-attention.oga`, `message-new-instant.oga` and `message-sent-instant.oga`.
- `gh` 2.108.0, `qdbus6` and `canberra-gtk-play` are present.
- `qdbus6 … Properties.Get org.freedesktop.Notifications Inhibited` returns `False`, exit 0.
- `gh api -i notifications` returns `200`, `X-Poll-Interval: 60`, `X-Ratelimit-Resource: core`.
- Repeating the call with `If-None-Match: <etag>` returns `HTTP/2.0 304 Not Modified`, exit code 1, stderr `gh: HTTP 304`, and `X-Ratelimit-Remaining` unchanged (confirms ADR-001).
- `gh api --help`: `-F, --field … (use "@<path>" … to read value from file)`, while `-f, --raw-field` has no file form (N-001).
- `gh auth status --active --hostname github.com --json hosts` returns `{login, active, state}` locally (N-002).
- A GraphQL dry-run (`rateLimit(dryRun: true)`) of six aliased `search(first: 50)` blocks, with reviewRequests, latestReviews, comments(last:1), reviews(last:1) and the commit statusCheckRollup, returned `cost: 14` (N-004).
- Project rules quoted in B-004 come from: `/home/jilles/git/kde-widgets/skills/plasma-widget/SKILL.md` (Non-negotiable rules, last bullet), `references/backend.md` (Contract 3 and 4), and `references/theming.md` (Locale and text).
- The scaffold `.github/workflows/release-please.yml` zips all of `contents`, so `contents/code/radar/` is already packaged. It does not yet run the unit suite (S8 covers that).

# Deferred Or Follow-Up

- The `P5Support` executable engine is a compatibility layer (references/backend.md). Keep every invocation behind one `run()` function, as the reference advises, so a future replacement touches one block.
- Lifetime of the QML `Notification` objects (they must stay referenced so their actions can fire after the poll's result handler returns), and behavior of actions on notifications restored from history after a plasmashell restart. Worth an implementation note in S4.
- Items beyond the 200-per-set cap: revisit if users hit it. B-006's "skip absence processing for truncated relations" covers correctness meanwhile.
- When `gh pr checkout <url>` runs against GHE hosts with several remotes configured, confirm the behavior during S6 E2E.
