# Review Radar — Specification

Widget id `com.jilles.reviewradar` · repo `plasma-reviewradar` · KDE Plasma 6 plasmoid · QML + Python 3 stdlib backend · data via the `gh` CLI.

---

# Part I — Product

## Overview

- **Motivating Problem**: coding agents made opening PRs cheap, so the bottleneck is now the review wait. Review requests also arrive without any useful notification, so PRs sit unreviewed. The simplest end-to-end behavior that solves it: **a panel icon that shows, without opening a browser, how many GitHub items need me right now, and a popup that lists them grouped as *Needs me*, *Changed* and *Waiting on others*, each item one click away from its page.** Slice S2 delivers that outcome. Slice S1 is its backend half.
- **Who it is for**: a developer who authors many PRs (often agent-generated), reviews other people's PRs and tracks issues on github.com (or one GitHub Enterprise host per widget instance), and lives in KDE Plasma 6.
- **Why it is valuable**:
  - It turns "go check GitHub" into a glanceable signal and an audible cue at the moment an item starts needing me.
  - It is honest about the state of every item: needs me, changed since I looked, or waiting on someone else.
  - It reuses the existing `gh` login, so there is no token setup.

## Goals

- From the panel, I can see the count of items that need me, whether anything changed since I last looked, and whether I have items waiting on others, without opening anything.
- I get a KDE notification (with a sound) when an item **starts** needing me. "Changed" and "waiting" transitions get their own distinct sound, at most one sound per poll.
- The popup lists every tracked item grouped by status, with the reason it is there ("CI failing", "Changes requested", "Review requested", …). It opens the item in the browser in one click.
- I can filter what I see (type, relation, status, reason, repo/org, text) and I can silence whole classes of items (team requests, drafts, excluded repos/orgs, bots).
- I can mark an item seen (or mark it as unseen again to revisit it later), snooze it, mute it, copy its URL or copy its `gh pr checkout` command.
- The widget never needs a token, never exceeds a small fraction of my GitHub rate limit, and never floods me after a suspend or a first install.

## User Stories

Canonical catalog: [Full user stories](_user_stories.md)

- US-001–US-004 — Panel signal: badge count, changed dot, waiting ring, pulse, tooltip.
- US-005–US-010 — Popup list: sections, item rows, open, mark seen, mark all seen, sizing and scroll.
- US-011–US-016 — Classification: needs-me reasons, waiting reasons, change detection, closed/merged lifecycle, bots, re-requested reviews.
- US-017–US-021 — Notifications and sound: needs-me popup, per-status sounds, coalescing, DND, baseline and catch-up.
- US-022–US-025 — Filters: scope (silencing) settings, view filters, persisted filters with the hidden banner, text search.
- US-026–US-029 — Item actions: snooze, mute and unmute, copy URL, copy checkout command.
- US-030–US-034 — Data and resilience: gh account and host, hybrid polling, rate-limit backoff, error states, manual refresh.
- US-035 — Settings: configuration pages.

## Core Features

1. **Panel indicator** (compact representation)
   - The `vcs-merge` icon carries:
     - a numeric badge with the *needs me* count;
     - a small dot when unseen changes exist;
     - a thin ring when anything is waiting on others;
     - a one-shot pulse when the needs-me count grows.
   - The tooltip summarizes the counts and the last update time.
   - Click toggles the popup. Middle-click forces a refresh.
2. **Popup list** (full representation)
   - Header: counts, refresh, mark-all-seen, sort menu, filter menu, settings.
   - Optional banners for errors, rate limits and hidden-by-filter counts.
   - Three collapsible sections in the fixed order **Needs me → Changed → Waiting on others**.
   - A sort menu orders the rows **inside** each section (the sections stay fixed): *Priority* (default: reason severity, then most recent update), *Most recent activity* (`updatedAt` descending), *Waiting longest* (`updatedAt` ascending), *Repository (A–Z)* (case-insensitive, then most recent) or *Newest created* (`createdAt` descending, then number descending). Items without the time sort last. The choice persists in `sortOrder` (default `priority`). Sorting runs in QML (`filters.js`) over the snapshot items: no backend call, no API cost.
   - Each row shows the type icon, `owner/repo#number`, the title (wraps to 2 lines), reason chips, a change summary when changed, and the relative update time.
   - The popup grows with content up to 75% of the screen height, then scrolls vertically. It never scrolls horizontally.
3. **Classification engine** (backend)
   - Every poll classifies each item into exactly one status (`needs_me` or `waiting`), with a list of reasons.
   - It computes the `changed` flag by comparing a per-item fingerprint against the fingerprint last seen by the user.
4. **Notifier**
   - After each poll it emits KDE popups for newly needs-me items (by default) and one sound for the most important transition class.
   - It respects Do Not Disturb.
   - It stays silent on the first run, and sends one summary after a suspend or an offline gap.
5. **Filters**
   - **Scope** settings (config page) decide what is tracked at all. Items out of scope are invisible and silent.
   - **View** filters (popup filter menu) only narrow the visible list. They persist, and they are always disclosed by a "N hidden · Clear" banner.
6. **Item actions**
   - Open (also marks seen), mark seen, mark as unseen (on a seen item), snooze (1 h / 4 h / tomorrow 09:00 / until it changes), copy URL, copy `gh pr checkout <n> -R owner/repo` (PRs only; on a host other than github.com, `gh pr checkout <url>`), mute.
7. **Hybrid poller**
   - Every 60 s the backend checks the cheap `/notifications` endpoint with an ETag; a 304 costs nothing.
   - The full GraphQL query runs every 3 min, or earlier when notifications show activity on a relevant thread (one that can affect what we track; see Polling and limits). The early run never comes sooner than 60 s after the previous one.
   - The poller backs off on low rate limits.

Interaction: the poller feeds the classifier. The classifier output plus the user's seen/snooze/mute state feeds both the panel indicator and the notifier. Scope filters apply before classification output reaches the indicator and the notifier. View filters apply only to the popup list.

## Business Rules

### Tracked sets (scope)

Each poll fetches these open, non-archived sets for the authenticated account on the configured host:

| Relation           | Query qualifier                                       | Default                                                  |
| ------------------ | ----------------------------------------------------- | -------------------------------------------------------- |
| `authored` PR      | `is:pr is:open author:@me`                            | on                                                       |
| `review_requested` | `is:pr is:open user-review-requested:@me -author:@me` | on                                                       |
| `team_requested`   | `is:pr is:open review-requested:@me -author:@me`, minus the direct set | fetched, **silenced** (`includeTeamRequests=false`) |
| `reviewed`         | `is:pr is:open reviewed-by:@me -author:@me`           | on                                                       |
| `authored` issue   | `is:issue is:open author:@me`                         | on                                                       |
| `assigned`         | `is:open assignee:@me` (issues and PRs)               | on (`includeAssigned=true`)                              |

- Every query also carries `archived:false` plus one `-org:<x>` or `-repo:<o/r>` per entry of `excludedRepos`.
- One item can hold several relations. It appears once, with all its relations.
- Draft PRs are silenced by default (`includeDrafts=false`).
- An item is **silenced** when it falls out of scope, is snoozed or is muted. A silenced item:
  - never appears in the popup lists;
  - never counts in the badge, dot or ring;
  - never notifies or plays a sound.
  - The popup footer discloses silenced counts in the order out of scope · snoozed · muted ("4 out of scope · 2 snoozed · 1 muted"). Zero counts are left out, and the line is hidden when all are zero. Each silenced item counts once, by precedence out of scope > muted > snoozed.

### Status and reasons (evaluated in this order; first match decides status)

`needs_me` reasons (an item can carry several):

| Reason              | Condition                                                                                   |
| ------------------- | ------------------------------------------------------------------------------------------- |
| `review_requested`  | I am a *direct* requested reviewer (also when a review is re-requested after I reviewed)   |
| `team_review`       | Only a team I belong to is requested (only when `includeTeamRequests=true`)                 |
| `changes_requested` | My PR, `reviewDecision = CHANGES_REQUESTED`                                                 |
| `ci_failing`        | My PR, last commit `statusCheckRollup.state ∈ {FAILURE, ERROR}`                             |
| `conflict`          | My PR, `mergeable = CONFLICTING`                                                            |
| `ready_to_merge`    | My PR, `reviewDecision = APPROVED` (or no review required) ∧ checks `SUCCESS` or none ∧ `mergeable = MERGEABLE` ∧ not draft |
| `new_comment`       | Latest comment or review on an item I authored, reviewed or am assigned to is by a **human other than me**, newer than my last *seen* of that item |
| `assigned`          | The item entered the `assigned` relation since my last seen                                 |

`waiting` reasons, used when no needs-me reason applies:

| Reason               | Condition                                                         |
| -------------------- | ----------------------------------------------------------------- |
| `awaiting_review`    | My PR with no decision, or with reviewers still requested          |
| `checks_running`     | My PR, checks `PENDING` or `EXPECTED`                              |
| `checking_mergeable` | My PR, `mergeable = UNKNOWN` (GitHub still computing)              |
| `awaiting_author`    | A PR I reviewed, not currently re-requesting me                    |
| `open`               | An issue or assigned item with no needs-me reason                  |

- "Human": the author's `__typename` is `User`, or the author login is in `botsAsHumans`. Any other author (`Bot`, `Mannequin`, or missing) is non-human. **A non-human action never creates `new_comment`**. It can only make the item `changed`.
- **Changed**: each item has a fingerprint built **only from GitHub facts**: `reviewDecision`, checks state, `mergeable`, draft flag, `state`, latest comment/review author and timestamp, the requested-reviewer set and the assignee set. Derived values (status, reasons) and anything that depends on `seenAt` or on settings are excluded, so marking an item seen never makes it changed on the next poll.
  - `changed = (current fingerprint ≠ seen fingerprint)`. The seen fingerprint is stored when the user opens the item, marks it seen or marks all seen, and by the implicit seen below.
  - **My own actions never count as a change** (operator decision). When every fact that differs from `seenFacts` is explained by my own latest comment or review, the backend advances `seenFingerprint` and `seenFacts` to the current facts silently, as an implicit seen: the item is not changed, there is no `became_changed` transition, no changed sound and no change summary. Later changes by anyone else are measured from there and count as usual. A fact is explained by me when:
    - `lastComment` or `lastReview` moved and now names my login (case-insensitive);
    - `reviewDecision` moved while `lastReview` moved to me (my approval or change request);
    - `reviewRequests` only lost entries while `lastReview` moved to me: my own user request, or a team request on a team-requested item (my review fulfils it).
  - Any other differing fact (state, checks, mergeable, draft, assignees, an added request, a comment or review by anyone else) is not mine, and then the whole difference counts as today. GitHub data names no actor for merges, closes, pushes, draft flips or assignments, so those always count, also when I did them. Only the latest comment and latest review are known: someone else's review that is followed by mine within one poll interval is hidden behind mine, and a decision change in that interval is attributed to me.
  - The implicit seen keeps `seenAt` (`new_comment` already ignores my own latest activity). Status transitions still follow their own rules: my review on a requested PR moves it needs-me → waiting (`entered_waiting`, which follows the waiting popup and sound settings, off by default).
  - A brand-new item gets `seen fingerprint = current` at baseline (first run), and `changed = true` otherwise. Outside baseline its transition is the entry into its own status (`entered_needs_me` or `entered_waiting`), never `became_changed`, because `changed` was never false. A new waiting PR therefore follows the waiting popup and sound settings (off by default).
  - **Mark as unseen** (operator adjustment): `act unseen ID…` makes a seen item show as changed again, so the user can come back to it later. It is stored as `pendingChange = {"code": "unseen"}` and counts like any change (changed dot, *Changed* section unless needs-me, `counts.anyChanged`, the icon dot, *Mark all as seen*).
    - It is silent: the act records the changed marker as already notified, so neither the act nor a later poll sends a popup or plays a sound, whatever the notification settings.
    - It stays until the item is seen again (open, mark seen, mark all seen, or a KDE notification's *Open*). An unchanged fingerprint never clears it.
    - A later change by someone else is named as usual ("CI: passing → failing") instead of "Marked as unseen", and the item stays changed. Because `changed` was already true, it is not a new `became_changed` edge (no changed popup or sound), exactly as for an item that changes twice before being seen; a needs-me reason it gains still notifies.
    - My own comment or review after the mark is an implicit seen (the rule above) and clears the mark too: acting on the item on GitHub is revisiting it.
    - `seenAt` is kept, so it does not revive `new_comment` or `assigned`. A merged or closed item, or one that already carries a pending change, is changed until seen anyway: `unseen` leaves it as it is.
  - The change summary names the first differing field in human words ("CI: running → failing", "Approved", "New comment by @alice", "Merged"). It compares the current facts with the facts stored at the last seen (`seenFacts`). When no coded field differs (for example only the assignees changed), or no seen facts exist, the summary is `updated` ("Updated").
- **Section placement**: `needs_me` → *Needs me* section (with a changed dot on the row if changed); otherwise changed → *Changed* section; otherwise → *Waiting on others*.
- **Closed or merged lifecycle**: when a tracked item leaves every search result, the backend fetches it by node id. The lookup also returns `author`, `reviewRequests` and `assignees`, so relations are decided from the item itself, never from its absence in search. Absence is ignored for relations reported as `truncated`.
  - If the lookup finds nothing (deleted, or no longer accessible), the entry is dropped silently.
  - If it is `CLOSED` or `MERGED`, it stays visible in *Changed* ("Merged", "Closed") until the user sees it, then it is dropped. It keeps the relations it had, and it shows once even when snooze is active. If it reappears in search, it returns with the change `reopened`.
  - If it is still open and the lookup shows a relation still applies, the item is kept as it is (search flapping).
  - If it is still open but no relation applies any more (e.g. a review request was withdrawn), it is hidden silently. Its entry stays as a tombstone (`orphanSince`) for 3 days, keeping `seenFingerprint`, `notified`, snooze and mute. If the item returns within that time it continues from the tombstone without a transition. After 3 days the entry is deleted.
- **Snooze**: hides the item until the chosen instant or, for *until it changes*, until its fingerprint differs from the fingerprint at snooze time. An expired snooze makes the item visible and `changed = true`.
  - A timed snooze returns with the change `snooze_ended`. An *until it changes* snooze stores the facts at snooze time and returns with the summary of what changed. My own actions (rule above) never end it: when only they moved, the snooze fingerprint and facts advance silently.
  - Only a poll that emits events ends an expired snooze for good and announces the return. `act` and error snapshots show the item, and the next poll announces it.
  - Marking a returned item seen ends its snooze. A snooze that expires while the item is a tombstone is cleared, and the item returns without a transition.
- **Mute**: hides the item until unmuted from the settings page. A muted item that gets closed or merged is dropped. Unmuting brings the item back without a popup or sound: its current conditions count as already announced.

### Notifications and sound

- **Transitions** per poll:
  - `entered_needs_me` (an item is now needs-me and was not, or it gained a needs-me reason);
  - `became_changed` (`changed` went false→true and the item is not needs-me);
  - `entered_waiting` (a new waiting item, or needs-me→waiting).
  - Silenced items produce no transitions.
- **KDE popup**: by default only for `entered_needs_me` (`notifyNeedsMe=true`, `notifyChanged=false`, `notifyWaiting=false`).
  - One popup per item, titled by reason ("Review requested", "CI failing", …), with body `owner/repo#n · title`, and an *Open* action and default action that open the URL and mark it seen.
  - More than 3 popups in one poll collapse into one summary popup ("5 items need you").
- **Sound**: at most **one** sound per poll, chosen by priority `needs_me` > `changed` > `waiting` among the transitions present.
  - The sound plays even if that class has no popup.
  - Per-status sound settings:
    - enabled (default on for needs me and changed, **off for waiting**, so the many PRs agents open do not each play a sound);
    - source: theme event id or a custom file. The settings picker lists every sound of the installed sound themes (`radar.py list-sounds`: `sounds/<theme>/stereo/*.{oga,ogg,wav,flac}` across `XDG_DATA_HOME` then `XDG_DATA_DIRS`, the KDE theme from `kdeglobals` `[Sounds] Theme` and what its `index.theme` inherits first, then `ocean`, then `freedesktop`; deduplicated by file name, the first theme winning). A listed sound is stored as `event:<id>` when the player can resolve the id (the KDE theme chain or `freedesktop`: canberra follows the GTK sound theme, which Plasma keeps in sync), else as `file:<path>`, so playback stays the existing canberra path. *Custom file…* opens the file dialog in the current custom file's folder, else the theme's `stereo` folder, else `/usr/share/sounds`;
    - defaults `message-attention` (needs me), `message-new-instant` (changed), `message-sent-instant` (waiting).
- **Summaries** (coalesced and catch-up) count only the classes whose popups are enabled. When no class in the poll has popups enabled, no summary popup is sent; the sound rule still applies.
- **Do Not Disturb**: when `org.freedesktop.Notifications` reports `Inhibited = true`, no sound plays. Popups are still sent; Plasma keeps them in history.
- **Baseline**: the first successful full query for an account and instance stores everything as seen and emits no popup and no sound. "First" means the state has no `full.lastSuccessAt`, which covers a missing state file, a corrupt state file, `act reset` and a newly active account.
- **Catch-up**: every tick that reaches GitHub, or that waits on purpose, records `expectedTickAt`, the snapshot's `nextPollAt`. Ticks that fail without reaching GitHub (offline, signed out, other errors) do not move it, so an offline stretch is measured from the last good tick.
  - A tick that starts more than `max(3 × effective full interval, 10 min)` after `expectedTickAt` (suspend, the widget not running, or offline) sets `catchUpPending`. Catch-up never applies before the first successful full query.
  - While `catchUpPending` is set, a poll's transitions collapse into one summary popup ("While you were away: 2 need you, 3 changed") and one sound. The next successful full query clears the flag.
- Self-imposed waits (low budget, secondary backoff, exhausted limit) never trigger catch-up: ticks still run during them and record `expectedTickAt`; they just skip the full query.
- **No duplicates**: a transition is notified at most once. Re-running a poll on the same data emits nothing.

### Polling and limits

| Setting                   | Default | Range                                                                  |
| ------------------------- | ------- | ---------------------------------------------------------------------- |
| `notificationsInterval`   | 60 s    | 60–600 s (never below GitHub's `X-Poll-Interval`)                      |
| `fullInterval`            | 180 s   | 120–3600 s                                                             |
| Minimum gap between full queries | 60 s | fixed                                                            |
| Low-budget threshold      | GraphQL `remaining < 500` | full interval stretched to ≥ 600 s until `resetAt` |

- Rate modes, in precedence order: `exhausted` > `secondary_backoff` > `low_budget` > `normal`. Outside `normal` there are no notifications checks and no early triggers: the check exists only to feed the early trigger, and a backoff must not call the API. QML ticks keep running, gated by `nextPollAt`.
- Early trigger: a notifications 200 triggers an early full query when a relevant thread was updated after the last full run. A thread is relevant only if it can affect what we track: its subject (repo + number parsed from `subject.url`) is a state entry that can become visible, or its `reason` can create a new tracked item: `review_requested`, `author` or `assign` (only with `includeAssigned`). An entry can become visible when it is in scope under the current settings and not muted, or when it is out of scope only because it is a draft (a ready-for-review flip needs a full query to notice). Muted entries, entries of excluded repos and team-requested entries silenced by `includeTeamRequests=false` do not count. Team review requests arrive with reason `review_requested` (GitHub uses it for "you, or a team you're a member of"), so they still trigger once on creation; `team_mention` only means an @team mention, creates no tracked item and is not a creating reason. Other threads on items that cannot become visible (`mention`, `team_mention`, `subscribed`, `ci_activity`, `state_change`, `comment` …) never trigger an early run and never set `activityAt`. The 304/ETag check and the 60 s gap are unchanged. (E2E-013 found a busy mention-only thread on an untracked repo driving the budget toward the worst case.)
- When `/notifications` is unavailable (`notifications_unavailable`), the endpoint is probed again only alongside a full query.
- Exhausted primary limit: no queries until `resetAt`.
- Secondary limit (HTTP 403/429 with `Retry-After`): wait `Retry-After`, then double the full interval up to 30 min, and restore it after one success.
- Manual refresh is always allowed, but no more often than once per 10 s, and never inside an exhausted-limit window. In that window the refresh button is disabled and its tooltip says why.
- Budget: one full query costs about 21 GraphQL points (measured `rateLimit.cost` of the implemented query; extra pages and node lookups add to it). At the defaults that is about 420 points/h of 5 000 (≈ 8.4%). Worst case with early triggers capped by the 60 s gap: ≈ 1 260/h (≈ 25%). A notifications 304 costs nothing. The settings hint reads `rate.lastCost` of the last full run from the state file (`radar.py state`). Before any full run has reported a cost it falls back to 14 (`DEFAULT_FULL_COST` in `contents/ui/configpages.js`).

### Account

- Account = `gh`'s active account for `ghHost` (default `github.com`). One host per widget instance.
- State is per `host + login + widget instance`. Each widget instance is independent (user decision): it has its own seen, snooze, mute and notification history, and notifies on its own. Marking an item seen in one instance does not affect another.
- Switching the active `gh` account shows the new account's items, and the first poll for it is a baseline.
- The scope settings are hashed (`scopeHash`) into the state. When the hash changes, ids that were not in scope before enter as baseline: no popups, no sound, not changed.
  - Each entry persists `inScope`, so an id newly in scope enters as baseline whichever path evaluates it first (poll, cache tick or `act`).
  - Only a successful full query commits the new `scopeHash`. Cache ticks, notifications-only ticks, `act` and error ticks keep the stored hash, so the next full query still baselines ids it fetches for the first time after the change (for example after an exclusion is removed).
  - Out-of-scope entries are never looked up, so their node can be stale (an excluded item may have closed meanwhile). Those evaluations therefore never baseline a newly-in-scope id whose node the last full query did not refresh (`lastPresentAt` older than `full.lastSuccessAt`): it stays out of scope (hidden, `inScope` unchanged) until the next full query looks it up and baselines it there, so it is never announced later as merged or closed.

## User Experience

- **Persona**: *Reviewer-author* — juggles their own (often agent-made) PRs and incoming review requests, wants to be interrupted only when something needs them, and keeps a vertical or horizontal Plasma panel.
- **First use**:
  1. Add the widget.
  2. It shows a spinner, then a baseline list with no sound.
  3. If `gh` is missing or not logged in, the popup shows a placeholder with the exact command to run (`gh auth login`).
- **Daily loop**:
  1. The badge shows "2"; a sound and a popup "Review requested — o/r#41".
  2. Click the icon: the popup opens with *Needs me* first.
  3. Click the row: the browser opens, and the row moves to its real status.
  4. "Mark all seen" clears the dots.
- **Triage**: the filter menu narrows to "PRs · Review requested · org acme". The banner "7 hidden · Clear" keeps the hidden items discoverable.
- **Accessibility**:
  - Full keyboard navigation (Tab/arrows between rows, Enter opens, Space marks seen, Menu key opens the row menu).
  - Every icon-only button has an accessible name and a tooltip.
  - Status is never conveyed by color alone: section headers, reason chips and the badge number carry text.
  - Animations follow the global animation speed (`Kirigami.Units` durations, 0 = off).
  - All colors come from `Kirigami.Theme`.
- **Discoverability**: tooltips on every control. The settings page is reachable from the popup header. The middle-click refresh is mentioned in the tooltip.

Screen-by-screen surface map: [UI/UX change map](_uiux.md).

## High-Level Technical Constraints

- Data access only through the `gh` CLI (user constraint). No tokens are stored or prompted for, and no other network client is used.
- Plasma 6 API only. Python 3 stdlib only. No compiled code. The widget is installable by copy with `kpackagetool6` (plugin convention).
- Rate budget as in *Polling and limits*.
- Respect the system theme, colors, fonts, animation speed, and DND (plugin convention: no hardcoded colors or sizes; `pw check` theme lint must pass).
- **English everywhere** in UI strings, metadata, README and repository (plugin convention).
- Privacy: item data stays on the machine (`${XDG_STATE_HOME:-~/.local/state}/reviewradar/`). Nothing is sent anywhere but the configured GitHub host through `gh`.
- Manageability: the backend is a CLI with JSON output, usable from a terminal or by an agent for inspection and repair (see `_dx.md`).
- Extension ecosystem: not applicable.

## Non-Goals (Out of Scope)

- Writing to GitHub (approving, commenting, merging, re-requesting) — the widget is read-only by user decision; actions open the browser or copy commands.
- Multiple hosts or accounts in one instance. Add another widget instance for another host.
- Notifications for repos or items I have no relation with (watching, mentions-only threads, discussions, releases).
- KDE Store publication (plugin convention: GitHub releases only).
- Avatars or other images downloaded from GitHub (keeps the network surface to `gh` only).

## Open Questions

None blocking. Assumptions taken where the interview did not decide are listed in *Assumptions and Defaults*.

---

# Part II — Technical

## Executive Summary

The plasmoid is a thin QML front end over a stateful Python stdlib backend, `contents/code/radar.py`.

- QML runs the backend through the `executable` engine of `P5Support.DataSource`. The calls are `radar.py poll`, `radar.py act`, `radar.py check-sound` and `radar.py list-sounds`. QML renders the JSON snapshot the backend prints.
- The backend owns everything with rules:
  - talking to `gh` (REST `/notifications` with ETag, plus one GraphQL query with aliased searches);
  - classification;
  - fingerprint diffing;
  - seen, snooze and mute state;
  - transition detection, coalescing, baseline and catch-up;
  - rate-limit backoff;
  - DND detection.
- The backend returns **codes and parameters, never user-facing text** (project rule: backends never format). QML owns presentation, all wording through `i18n()`/`i18np()` in one pure `contents/ui/labels.js`, time formatting with `Qt.locale()`, view filters, KDE popups (`org.kde.notification`) and sound playback (`canberra-gtk-play`, launched through the same executable engine).

This split keeps every business rule in a single, unit-testable Python module with fixture-driven tests, and keeps QML declarative.

Trade-offs:

- QML spawns a short-lived process per tick (every 60 s), instead of keeping a daemon. That is cheap and keeps the plugin's no-daemon, install-by-copy model.
- State lives in one JSON file per widget instance under `${XDG_STATE_HOME:-~/.local/state}`, guarded by `fcntl.flock`. The poll is two-phase: the lock is never held during network calls, so a click is never blocked by a slow poll and never overwritten by it.

## MVP Boundary

- **MVP** = slices **S1–S4**:
  - S1: backend fetch, classify and snapshot;
  - S2: panel indicator and popup sections with open and mark seen;
  - S3: hybrid polling and rate-limit resilience with error states;
  - S4: notifications, sound, DND, baseline and catch-up.
- **S1+S2 ship first** and solve the Motivating Problem: a glanceable needs-me count and a grouped list, refreshed on a timer.
- **Post-MVP**: S5 filters, S6 item actions, S7 settings polish and sound picker, S8 docs, screenshots and publish.
- **Out of scope**: see Non-Goals.

## Developer Experience

- [Developer experience contract](_dx.md):
  - the `radar.py` CLI (`poll`, `act`, `check-sound`, `list-sounds`, `state`), its snapshot JSON schema and error codes;
  - the KConfigXT keys;
  - the `RADAR_GH`, `RADAR_STATE_DIR` and `RADAR_NOW` test hooks;
  - the `pw` workflow commands.
- [UI change map](_uiux.md) — compact indicator, popup, row, filter menu, banners, config pages, KDE popup.

## System Architecture

```
┌──────────── plasmashell (QML) ────────────┐        ┌──── radar.py (per tick) ─────┐
│ main.qml                                   │  exec  │ cli → Poller                 │
│  ├ Ticker (Timer 60 s / middle-click)      │──────▶ │   ├ GhClient ── gh api ──────┼──▶ GitHub
│  ├ Backend (P5Support.DataSource)          │◀────── │   ├ Classifier               │    (host)
│  ├ CompactIndicator (badge/dot/ring/pulse) │  JSON  │   ├ Differ / Notifier        │
│  ├ PopupView (sections, filters, banners)  │        │   ├ StateStore (flock)  ─────┼──▶ ~/.local/state/
│  ├ Notifier (org.kde.notification)         │        │   └ Dnd (qdbus6)             │     reviewradar/
│  └ SoundPlayer (exec canberra-gtk-play)    │        └──────────────────────────────┘
└────────────────────────────────────────────┘
```

- **Ticker** (QML): a `Timer` firing every `notificationsInterval`. It is single-flight: no new `poll` starts while one runs. A watchdog (45 s, above the backend's 25 s deadline) clears the flag only if the process never answers. A tick is skipped when the snapshot's `nextPollAt` is in the future, unless the user forced it.
- **Backend source** (QML): builds the command line, quoting every interpolated value with `shq()` (plugin rule), and parses stdout JSON. A parse failure becomes the `backend_crashed` error state. Every snapshot carries a monotonic `seq`; QML ignores any snapshot whose `seq` is lower than the last one applied.
- **Poller** (Python), two-phase:
  1. Under the lock: read state, assign the next `seq`, run `plan_tick` (is the notifications check due? the full query?), record the tick attempt. Release the lock.
  2. Without the lock: call `GhClient`, all calls sharing one **25 s deadline**.
  3. Under the lock again: re-read the state (an `act` may have written meanwhile), merge only GitHub-derived fields (`node`, fingerprints, rate, ETag), run `Classifier`, then `Differ` against the state just read, write atomically. Release.
  4. Print the snapshot.
  - Delivery is **at most once**: transitions are marked `notified` in step 3. If QML discards the output (stale `seq`, crash), those popups are lost rather than repeated.
- **Act** (Python): `act` verbs take the lock, change only user fields (seen, unseen, snooze, mute), reclassify from the persisted `node` and print a cache snapshot. They never call the network, so they return at once.
- **GhClient**: runs `gh api` subprocesses with a 20 s timeout.
  - REST: `gh api -i notifications -H "If-None-Match: <etag>"`. It parses the HTTP status line, because `gh` exits 1 on 304.
  - GraphQL: `gh api graphql -F query=@<file>` (`-F`, since `-f` does not read files) with aliased `search` blocks and a `rateLimit { cost remaining resetAt }` block.
  - Node lookups with `nodes(ids:)` return state plus `author`, `reviewRequests` and `assignees` (B-006 rule).
  - The active login comes from `gh auth status --active --hostname <host> --json hosts`, which costs no API points, so 304 ticks stay free.
- **Classifier**: pure function from raw nodes, the account login and settings to items with relation, status and reasons.
- **Differ / Notifier**: pure function from previous state, current items, settings and now to new state, transitions and the events to emit (popups and the sound class).
- **StateStore**: JSON file per `host-login-instance` with an atomic write (tmp + `os.replace`) under `fcntl.flock`. A corrupt file is moved to `*.corrupt-<ts>` and treated as first run (baseline). `act reset` takes the same lock.
- **Dnd**: `qdbus6 org.freedesktop.Notifications /org/freedesktop/Notifications org.freedesktop.DBus.Properties.Get org.freedesktop.Notifications Inhibited`. Failure counts as not inhibited.
- **Notifier (QML)**: creates a `Notification` with componentName `plasma_workspace` and eventId `notification` (the notifyrc action is Popup only, so there is no double sound). The default action and the *Open* action call `Qt.openUrlExternally(url)` followed by `act seen`.
- **SoundPlayer (QML)**: `canberra-gtk-play -i <event>` or `-f <file>`, launched detached through the executable engine. It is skipped when the snapshot says `dnd: true` or `events.sound` is null.

External: GitHub REST and GraphQL through `gh`; the freedesktop notifications service; the libcanberra sound theme.

## Architectural Boundaries

- `contents/ui/*.qml` never parses GitHub data and never decides status. It consumes only the snapshot schema (`_dx.md`).
- `contents/code/radar.py` is the single backend entry point. Supporting modules live beside it in `contents/code/radar/` as a stdlib package:
  - `gh.py`, `classify.py`, `diff.py`, `state.py`, `query.graphql`, `dnd.py`;
  - `poller.py` (two-phase poll, `act`, snapshot), `schedule.py` (tick plan, rate modes, catch-up), `settings.py` (clamping, `scopeHash`), `sound.py` (`check-sound`, `list-sounds`), `clock.py` (`RADAR_NOW`).
- The QML helpers are pure `.pragma library` files with no Qt calls, each covered by Qt Quick Test:
  - `contents/ui/labels.js`: wording (reason, change, error, summary, popup texts via `i18n`/`i18np`, times via `Qt.locale()`);
  - `contents/ui/filters.js`: view filters, search and the in-section sort;
  - `contents/ui/command.js`: the `shq()` quoting, every backend and sound command line, the `--settings` JSON, `seq` ordering, the tick gate and the checkout command;
  - `contents/ui/configpages.js`: settings-page helpers (state command, API-usage hint, sound picker model).
- Only `gh.py` runs `gh`. Only `dnd.py` runs `qdbus6`. `classify.py` and `diff.py` have no I/O.
- Tests live in `tests/` at the repo root. They are not packaged: `pw package` zips only `metadata.json`, `contents` and `LICENSE`.
- No QML module imports beyond Plasma/Kirigami/KF6 already present:
  - `org.kde.plasma.plasmoid`, `org.kde.plasma.core`, `org.kde.plasma.components`, `org.kde.plasma.extras`;
  - `org.kde.plasma.workspace.components` (BadgeOverlay), `org.kde.plasma.plasma5support`;
  - `org.kde.kirigami`, `org.kde.kcmutils`, `org.kde.notification`, `org.kde.kquickcontrolsaddons` (Clipboard);
  - `org.kde.ksvg` (KF6, `FrameSvgItem`: the section header reads the theme frame margins under its extra top inset);
  - Qt: `QtQuick`, `QtQuick.Layouts`, `QtQuick.Shapes` (ring), `QtQuick.Dialogs` (sound file picker), `QtQuick.Window` (`Screen.height`).

## Implementation Design

### Core Interfaces

```python
# contents/code/radar/classify.py
Relation = Literal["authored", "review_requested", "team_requested", "reviewed", "assigned"]
Status = Literal["needs_me", "waiting"]

@dataclass(frozen=True)
class Item:
    id: str                    # GraphQL node id, stable key
    kind: Literal["pr", "issue"]
    repo: str                  # "owner/name"
    number: int
    title: str
    url: str
    author: str | None
    is_draft: bool
    state: Literal["OPEN", "CLOSED", "MERGED"]
    relations: frozenset[Relation]
    status: Status
    reasons: tuple[Reason, ...]  # Reason(code, login=None, team=None), ordered by severity
    fingerprint: str           # sha1 of the GitHub-fact fields only (never status/reasons)
    facts: dict[str, str]      # fingerprint fields, used to build Change(code, field, from_, to, login)
    updated_at: str            # ISO-8601

def normalize(raw_node: dict) -> Node: ...   # GraphQL node → the persisted classifier input
def classify(nodes: Iterable[Node], login: str, settings: Settings, seen_at: Mapping[str, str]) -> list[Item]: ...
    # poll and act share this path: act reclassifies from the persisted Node, no network
def in_scope(item: Item, settings: Settings) -> bool: ...

# contents/code/radar/diff.py
@dataclass(frozen=True)
class Transition:
    item_id: str
    kind: Literal["entered_needs_me", "became_changed", "entered_waiting"]
    reason: str

@dataclass(frozen=True)
class DiffResult:
    state: State               # next persisted state
    visible: list[ViewItem]    # Item + changed, change, section, snoozed_until
    transitions: list[Transition]
    events: Events             # popups[], sound, summary, baseline

def diff(prev: State, items: list[Item], settings: Settings, now: datetime, dnd: bool) -> DiffResult: ...

# contents/code/radar/gh.py
class GhError(Exception):
    code: str                  # error codes from _dx.md Errors
    retry_after: int | None

def notifications_since(host: str, etag: str | None) -> tuple[int, str | None, list[dict], int]: ...
    # (status, etag, threads, poll_interval)
def search_all(host: str, queries: dict[str, str]) -> tuple[RawResult, RateInfo]: ...
def nodes(host: str, ids: list[str]) -> list[dict]: ...
def active_login(host: str) -> str: ...   # gh auth status --json, no API cost
```

### Data Models

State file `${XDG_STATE_HOME:-~/.local/state}/reviewradar/<host>-<login>-<instance>.json`, where `<instance>` is `Plasmoid.id` passed as `--instance` (`RADAR_STATE_DIR` overrides the directory):

```json
{
  "schema": 1,
  "host": "github.com",
  "login": "octocat",
  "instance": "42",
  "seq": 318,
  "scopeHash": "c1d2…",
  "lastTickAt": "2026-12-23T18:00:00Z",
  "expectedTickAt": "2026-12-23T18:01:00Z",
  "catchUpPending": false,
  "notifications": { "etag": "W/\"abc\"", "pollInterval": 60, "lastCheckedAt": "2026-12-23T18:00:00Z",
                     "unavailable": false, "activityAt": "2026-12-23T17:57:30Z" },
  "full": { "lastRunAt": "2026-12-23T17:58:00Z", "lastSuccessAt": "2026-12-23T17:58:00Z",
            "intervalOverride": null, "backoffUntil": null, "lastManualAt": null },
  "rate": { "remaining": 4890, "limit": 5000, "resetAt": "2026-12-23T18:40:00Z", "lastCost": 21 },
  "truncated": [],
  "items": {
    "PR_kwDOAbc123": {
      "fingerprint": "5e1f…", "facts": { "checks": "FAILURE", "reviewDecision": "REVIEW_REQUIRED" },
      "status": "needs_me", "reasons": ["ci_failing"], "relations": ["authored"],
      "seenFingerprint": "a9c0…", "seenFacts": { "checks": "PENDING", "reviewDecision": "REVIEW_REQUIRED" },
      "seenAt": "2026-12-23T17:40:00Z",
      "notified": ["entered_needs_me:ci_failing"],
      "snooze": null, "muted": false, "terminal": null, "orphanSince": null,
      "pendingChange": null, "inScope": true, "lastPresentAt": "2026-12-23T17:58:00Z",
      "node": { "kind": "pr", "repo": "acme/api", "number": 41, "title": "…", "url": "…",
                "author": { "login": "alice", "type": "User" }, "isDraft": false, "state": "OPEN",
                "createdAt": "2026-12-01T09:12:00Z", "updatedAt": "2026-12-23T18:01:12Z", "reviewDecision": "REVIEW_REQUIRED",
                "checks": "FAILURE", "mergeable": "MERGEABLE",
                "reviewRequests": [{ "type": "User", "login": "octocat" }], "assignees": [],
                "latestComment": { "login": "alice", "type": "User", "at": "2026-12-23T17:10:00Z" },
                "latestReview": null, "assignedAt": null, "relations": ["authored"] }
    }
  }
}
```

- `items.<id>.seenFingerprint STRING` — the fingerprint at the last open, seen or mark-all action. It drives `changed`.
- `items.<id>.seenAt ISO` — drives the `new_comment` and `assigned` reasons.
- `items.<id>.notified LIST` — transition keys already announced. Cleared for a key when its condition stops holding, so a later recurrence notifies again.
- `items.<id>.seenFacts OBJECT|null` — the facts at the last seen (or baseline). The change summary compares the current facts with it.
- `items.<id>.snooze {until: ISO|null, untilChange: STRING|null, facts?: OBJECT}` — `untilChange` holds the fingerprint at snooze time, and `facts` (until-change only) the facts behind it, so the return names what changed.
- `items.<id>.muted BOOL`.
- `items.<id>.terminal "MERGED"|"CLOSED"|null` — set when the item has left the search results and the node lookup reports it closed. The entry is deleted on seen.
- `items.<id>.pendingChange {code, …}|null` — a change kept until seen: `reopened` when a terminal item returns to search, the snooze-end change when a poll settles an expired snooze, or `unseen` when the user marks the item as unseen. Cleared on seen and on baseline.
- `items.<id>.inScope BOOL|null` — the scope result at the last evaluation. It drives baseline entry on scope widening.
- `items.<id>.lastPresentAt ISO|null` — the last full query that returned the item. It drives the 30-day retention.
- `items.<id>.node` — the normalized classifier input: every field `classify` and the snapshot need. Cache ticks, `act` and error snapshots are built from it alone, with the same item shape as a `graphql` snapshot.
- `items.<id>.node.createdAt ISO|null` — when the PR or issue was created on GitHub (a scalar of the item fragments, so the query cost is unchanged). It feeds only the *Newest created* sort; it is not a fingerprint fact, so it never makes an item changed. Older state files lack it until the next full query refreshes the node.
- `items.<id>.node.assignedAt ISO|null` — set when the item enters the `assigned` relation and kept while it stays. The `assigned` reason holds while it is newer than `seenAt`.
- `items.<id>.orphanSince ISO|null` — tombstone start for items hidden because no relation applies (deleted after 3 days).
- `seq INT` — monotonic snapshot counter; `scopeHash STRING` — hash of the scope settings, committed only by a successful full query; `full.lastManualAt ISO` — enforces the 10 s manual-refresh minimum.
- `lastTickAt ISO` — last tick attempt. Catch-up falls back to it only for states without `expectedTickAt`.
- `expectedTickAt ISO|null` — the `nextPollAt` recorded by the last tick that reached GitHub or waited on purpose. Catch-up is measured against it.
- `catchUpPending BOOL` — a catch-up gap was detected. Transitions collapse into a catch-up summary until the next successful full query clears it.
- `notifications.unavailable BOOL` — `/notifications` answered 403/404. It drives the degraded mode (probe only with a full query), the `notifications_unavailable` warning and `"notifications": "unavailable"` in the snapshot.
- `notifications.activityAt ISO|null` — the newest `updated_at` of a relevant thread (Polling and limits › Early trigger) seen by a notifications check. Activity newer than `full.lastRunAt` drives the early trigger.
- `truncated LIST` — the last full query's `{relation, shown, total}` entries. Every snapshot (cache ticks too) reports it.
- Per-instance pointer file `<host>-<instance>.instance.json` beside the state files: `{login, seq}`. `act` finds the account without calling `gh`, and `seq` stays monotonic across account switches.
- Retention: entries that no full query has returned for 30 days (`lastPresentAt`), and are not muted, are pruned.
- Older files load unchanged: missing fields take their defaults, and `schema` stays 1.

KConfigXT (`contents/config/main.xml`, group `General`): full key list in `_dx.md`. This replaces the template's `interval` and `showText` keys.

Snapshot (stdout of `poll`): schema in `_dx.md`. QML keeps the last snapshot in memory only.

### API Endpoints

There is no HTTP surface. The CLI contract lives in `_dx.md`. Internals:

- `poll` exit code is 0 whenever a JSON snapshot was printed, including error snapshots. This deliberately deviates from `references/backend.md` Contract 3 (exit non-zero on failure), because an error snapshot still carries the cached items the UI must keep showing; recorded in ADR-002. Non-zero exit only for usage errors (2) or an uncaught crash (1, with a traceback on stderr). QML treats non-zero exit or unparsable stdout as `backend_crashed`.
- On error the snapshot carries the cached items from state plus `error`, so the UI stays useful offline.

## Integration Points

- **GitHub via gh**:
  - Authentication: whatever `gh auth status --hostname <host>` holds.
  - Errors are mapped from `gh` stderr and HTTP status:
    - `gh` not on PATH → `gh_missing`;
    - "not logged" or 401 → `gh_unauthenticated`;
    - DNS, connection or timeout → `offline`;
    - 403/429 with `Retry-After` or "secondary rate limit" → `secondary_rate_limit` (checked first, before any other 403 mapping);
    - `rateLimit.remaining = 0` or "API rate limit exceeded" → `rate_limited`;
    - other → `api_error`.
  - `/notifications` 403/404 without `Retry-After` or the "secondary rate limit" text (token without the `notifications` or `repo` scope) → warning `notifications_unavailable`; the poller degrades to full-interval-only.
- **Notifications service (DBus)**: DND read only.
- **libcanberra** (`canberra-gtk-play`): sound. When it is missing, sound is unavailable. `check-sound` reports it, and the settings page disables the sound controls with an explanation.

## Impact Analysis

| Component | Impact Type | Description and Risk | Required Action |
| --- | --- | --- | --- |
| `contents/ui/main.qml` (template) | modified | replaced entirely by the Review Radar root; low risk (new widget) | rewrite |
| `contents/ui/configGeneral.qml`, `contents/config/config.qml` | modified | General page reworked; Scope, Notifications and Muted pages added | rewrite and add |
| `contents/config/main.xml` | modified | template keys `interval` and `showText` removed and replaced (delete targets; no users yet, so no migration) | rewrite |
| `contents/code/backend.py` | deprecated → deleted | template backend replaced by `radar.py` and the `radar/` package (delete target) | delete |
| `metadata.json` | modified | description already set; may add `X-Plasma-NotificationArea` hints: no | review only |
| `README.md` | modified | features, requirements (`gh`, `libcanberra`), screenshots | S8 |
| `${XDG_STATE_HOME:-~/.local/state}/reviewradar/` | new persisted user state, one file per instance | schema 1; future schema bumps must migrate losslessly or rebaseline silently (never re-notify). Files of removed instances are pruned after 30 days without a tick. | — |

Compatibility policy: pre-1.0 per release-please `bump-minor-pre-major`. State schema changes must rebaseline silently when no lossless migration exists.

## Extensibility Integration Plan

Not applicable: a standalone plasmoid with no extension points. Checked: no notifyrc is bundled (Plasma does not support per-plasmoid notifyrc; `plasma_workspace/notification` is reused), and no DBus service is exported.

## Agent Manageability Plan

- `radar.py poll --json` and `radar.py state --json` let an agent inspect exactly what the widget sees and why: reasons, fingerprints, rate budget and next poll.
- `radar.py act seen|seen-all|unseen|snooze|mute|unmute|reset` repairs or prunes state without the UI.
- `pw logs`, `pw check`, `pw preview`, `pw apply` from the kde-widgets plugin operate the widget.
- Errors are deterministic codes (`_dx.md` Errors).

## Config Lifecycle

- KConfigXT keys and defaults: `_dx.md` § KConfig. Validation is by kcfg `min`/`max`. The backend clamps again, so hand-edited config cannot break the rate rules.
- Settings reach the backend as one `--settings` JSON argument built by QML on every call, quoted with `shq()`. The backend stores no settings, only their `scopeHash`.
- `pw check` verifies that every `cfg_` alias matches a key in `main.xml`.
- No `config.toml`: Compozy config is unaffected.

## Testing Approach

- Python `unittest` (stdlib) in `tests/`, run with `python3 -m unittest discover -s tests`.
- QML JS helpers (`filters.js`: view filters and search; `command.js`: quoting, command lines, checkout command; `labels.js`; `configpages.js`) are tested with Qt Quick Test, `/usr/lib/qt6/bin/qmltestrunner -input tests/qml`.
- Fakes only at I/O boundaries:
  - a fake `gh` executable selected by `RADAR_GH` that serves recorded fixtures (`tests/fixtures/*.json`, including a 304 and the error stderr variants);
  - `RADAR_NOW` freezes time;
  - `RADAR_STATE_DIR` points at a temp directory.
- Unit: `classify`, `diff`, query building, error mapping, state store.
- Integration: `radar.py poll` end to end against the fake `gh` (process level).
- E2E: `pw check`, then `pw preview` with `RADAR_GH` fixtures for each UI state, then `pw apply` on the real panel against the real account for the golden path. Screenshots come from `pw screenshots`.
- Full case list: `_tests.md`.

## Development Sequencing

### Build Order

1. Snapshot JSON schema and fixtures (contract first). Gate: schema documented in `_dx.md`, fixtures recorded from the real API.
2. `classify` and `diff` (pure). Gate: unit suite green.
3. `gh`, `state`, `dnd` and the `poll` CLI. Gate: integration suite green against the fake `gh`.
4. QML indicator and popup consuming the snapshot. Gate: `pw check`, then preview with fixtures.
5. Notifier and sound. Then filters, actions, settings pages. Each is gated by `pw check` plus a preview run.
6. Docs, screenshots and publish via `pw screenshots` and `pw publish`.

### Technical Dependencies

- `gh` ≥ 2.40 logged in (present). `qdbus6` (present). `canberra-gtk-play` (present; optional at runtime). Plasma ≥ 6.0.

## Monitoring and Observability

- The backend writes one log line per poll to stderr. The executable engine discards it, so it is visible only when the backend is run by hand or through `pw logs` debug runs. The line is `poll source=<cache|graphql> notif=<304|200|skip> cost=<n> remaining=<n> items=<n> transitions=<n> ms=<n>`.
- The snapshot carries `rate` and `nextPollAt`. The popup footer shows "Updated 1 min ago · API 4 890/5 000" on hover, for user-visible budget monitoring.

## Technical Considerations

### Key Decisions

See the ADRs below. Minor decisions:

- **Python owns diff and state, not QML LocalStorage** — rules stay testable with stdlib, and file locking keeps overlapping ticks and clicks safe.
- **One GraphQL request with aliased searches** rather than several `gh search` calls — one request, one cost report, and the nested fields (checks, reviews, comments) needed for classification.
- **Badge via `WorkspaceComponents.BadgeOverlay`** (as the task manager uses), not a custom badge — theme-correct.
- **Clipboard via `org.kde.kquickcontrolsaddons` `Clipboard`** — present in KF6.

### Known Risks

- `search` returns at most 50 nodes per alias (we request `first: 50`). More than 50 open authored PRs would truncate.
  - Mitigation: read `issueCount`. When it is greater than the returned count, page with `after:` up to 200 per set and show "Showing 200 of N" in the footer.
- `mergeable` stays `UNKNOWN` right after a push. Mitigation: the `checking_mergeable` waiting reason; it is never treated as a conflict.
- `statusCheckRollup` is null for repos without CI. It counts as "no checks", which satisfies `ready_to_merge`.
- Plasma could change the `plasma_workspace/notification` event. Mitigation: the event exists since Plasma 5; on failure the `Notification` falls back to the default event.
- Each GraphQL `search` adds secondary-limit pressure. Mitigation: 6 searches per full poll, at most once per 60 s, plus the backoff rules.
- The full query costs about 21 points, 50% more than the first estimate of 14. Defaults use ≈ 8.4% of the hourly budget; sustained early triggers can reach ≈ 25%. Mitigation: early triggers need activity on a relevant thread (a tracked item, or a reason that can create one) newer than the last full run, the 60 s gap caps them, and the low-budget mode stretches the interval to ≥ 600 s below 500 remaining points. E2E-013 measures the real cost.
- Two instances on the same account double the API cost and may both notify. Accepted: independence was the user's choice; the README says one instance per account is the normal setup.
- QML `Notification` objects must stay referenced until closed, or their actions cannot fire. Implementation note for S4.

## Safety Invariants

1. Every read-modify-write of a state file happens under an exclusive `fcntl.flock` on `<state>.lock`, and the write is atomic (`tmp` + `os.replace`). **No network call ever runs while the lock is held.**
2. The poll's write phase re-reads the state and merges only GitHub-derived fields. User fields written by `act` (seen, snooze, mute) between the two phases are never overwritten.
3. Every `gh` call of one poll shares a 25 s deadline. QML never has two `poll` processes in flight for one instance: the single-flight flag clears on a result or on a 45 s watchdog, which is above the deadline.
4. QML applies a snapshot only if its `seq` is greater than the last applied one. A late result can never overwrite a newer view.
5. A transition key is emitted at most once while its condition holds (`notified` set), and marking it notified happens in the same locked write as the new state. Delivery is at most once: a discarded snapshot loses its popups instead of repeating them.
6. Marking an item seen can never make it changed: the fingerprint holds GitHub facts only. My own comment or review alone never makes it changed either (implicit seen).
7. Baseline, corrupt-state recovery and scope widening (`scopeHash` change) never emit popups or sounds.
8. No GraphQL request is sent while `now < backoffUntil` or while `rate.remaining == 0` and `now < resetAt`, manual refresh included.
9. Silenced items (out of scope, snoozed, muted) never contribute to counts, transitions, popups or sound.
10. An item absent from search is never deleted or re-announced on absence alone: the node lookup decides, and open items with no relation keep a 3-day tombstone. Absence is ignored for truncated relations.
11. Widget instances never share a state file.

## File References

### Repo Files

- `metadata.json` — plugin id, name, icon `vcs-merge`, category; Plasma API 6.0.
- `contents/ui/main.qml:36-60` — template pattern for the executable DataSource plus Timer, reused for the Ticker and Backend source (planned rewrite).
- `contents/config/main.xml` — template keys to delete and replace.
- `contents/code/backend.py` — template backend; delete target.
- `.github/workflows/release-please.yml`, `release-please-config.json` — release flow already scaffolded; the package step must include `contents/code/radar/`.
- `/home/jilles/git/plasmoids/com.jilles.systemglance/contents/ui/main.qml` — prior widget: ScrollView with no horizontal scroll, and inline components using ids instead of `parent.parent` (qmllint-clean pattern).
- `/home/jilles/git/kde-widgets/skills/plasma-widget/SKILL.md` — workflow and non-negotiable rules (theme, English, check before apply).
- `/home/jilles/git/kde-widgets/skills/plasma-widget/references/{theming,api,backend,config,publishing}.md` — theming lint rules, the DataSource backend pattern, the KCM config pattern and the publish flow.
- `/home/jilles/git/kde-widgets/skills/plasma-widget/scripts/pw` — the check, preview, apply, screenshots and publish tooling the tests and slices invoke.

### External References

Cited by concept, not vendored:

- GitHub GraphQL `search`, `rateLimit` and `PullRequest` fields (`reviewDecision`, `mergeable`, `statusCheckRollup`, `latestReviews`, `reviewRequests`); REST `GET /notifications` with conditional requests and `X-Poll-Interval`. These were verified against the live API during the interview: 304 on `If-None-Match`, about 4 points for 2 nested searches.
- `/usr/share/knotifications6/plasma_workspace.notifyrc` `[Event/notification]` — reused event, `Action=Popup`.
- `/usr/lib/qt6/qml/org/kde/plasma/workspace/components/BadgeOverlay.qml` — badge component.
- `/usr/lib/qt6/qml/org/kde/notification/` — `Notification` and `NotificationAction` QML types.

### Design and Analysis Sources

- Grilling session decisions Q1–Q26 (recorded in this spec's Business Rules and ADRs; no separate analysis file).

## Assumptions and Defaults

- A newly assigned item counts as `needs_me` (`assigned`) until seen. Afterwards it falls back to `waiting/open` unless another reason applies.
- An item that is still open but leaves all relations (review request withdrawn, unassigned) is dropped silently, not shown as changed.
- A review submitted by a human other than me (any state) counts as `new_comment` on PRs I authored.
- On PRs I reviewed, a new human comment after my last seen is `new_comment` (needs me). Otherwise the PR is `awaiting_author`.
- The *Open* action marks the item seen; the browser open itself cannot be confirmed.
- "Tomorrow" snooze means 09:00 local time the next day.
- Default sounds:
  - `message-attention` for needs me (on);
  - `message-new-instant` for changed (on);
  - `message-sent-instant` for waiting (**off** by default, user decision after review).
- Each widget instance is independent (user decision after review B-005).
- Tombstones for open items with no relation last 3 days.
- Popup width is 30 grid units. The maximum height is 75% of the screen height. Titles wrap to at most 2 lines and are then elided, with the full title in the tooltip.
- Sections start expanded. Their collapsed state persists in config.
- The pulse animation plays once (3 cycles of `Kirigami.Units.longDuration`) when the needs-me count increases.
- Pagination cap is 200 items per relation set.
- Pruning is after 30 days of absence.
- The minimum manual refresh gap is 10 s.

## Architecture Decision Records

- [ADR-001: Hybrid polling — ETag-conditioned notifications plus periodic GraphQL](adrs/adr-001.md) — cheap 60 s change detection, full classification every 3 min.
- [ADR-002: Python backend owns classification, diff and state](adrs/adr-002.md) — QML renders only; rules are unit-testable stdlib.
- [ADR-003: Two filter levels — scope silences, view filters only narrow](adrs/adr-003.md) — what is tracked versus what is shown.
- [ADR-004: Sound through canberra-gtk-play plus a reused plasma_workspace notification event](adrs/adr-004.md) — theme sounds or custom files, one sound per poll, no bundled notifyrc.
