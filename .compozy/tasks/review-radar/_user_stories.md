# User Stories: Review Radar

This is the canonical behavior catalog for Review Radar. It is a companion to `_spec.md`. Its consumers are:

- `_spec.md` Part II, for component mapping;
- `_uiux.md`, for surface states;
- `_tests.md`, for the coverage matrix.

## Personas

- **Reviewer-author**: a developer on KDE Plasma 6.
  - They author many PRs, often agent-generated.
  - They review colleagues' PRs and track issues on GitHub.
  - They want to be interrupted only when something needs them, and they want to see at a glance what is waiting on others.
- **Operator (agent or terminal user)**: inspects or repairs the widget's view of GitHub from a shell (`radar.py`, `pw`). They do this without the UI, for example to debug a wrong classification.

## Story Index

| ID     | Feature Area   | Persona          | Story                                                        |
| ------ | -------------- | ---------------- | ------------------------------------------------------------ |
| US-001 | Panel signal   | Reviewer-author  | Badge shows how many items need me                           |
| US-002 | Panel signal   | Reviewer-author  | Dot shows unseen changes; ring shows items waiting on others |
| US-003 | Panel signal   | Reviewer-author  | Icon pulses when the needs-me count grows                    |
| US-004 | Panel signal   | Reviewer-author  | Tooltip summarizes counts and freshness                      |
| US-005 | Popup list     | Reviewer-author  | Items grouped in Needs me → Changed → Waiting sections       |
| US-006 | Popup list     | Reviewer-author  | Each row tells what, where and why                           |
| US-007 | Popup list     | Reviewer-author  | Open an item in the browser in one click                     |
| US-008 | Popup list     | Reviewer-author  | Mark one item seen                                           |
| US-009 | Popup list     | Reviewer-author  | Mark all items seen                                          |
| US-010 | Popup list     | Reviewer-author  | Popup sized to avoid cutting info, scrolls vertically only   |
| US-011 | Classification | Reviewer-author  | Know exactly why an item needs me                            |
| US-012 | Classification | Reviewer-author  | Know why an item is waiting on others                        |
| US-013 | Classification | Reviewer-author  | See what changed since I last looked                         |
| US-014 | Classification | Reviewer-author  | Merged/closed items show once, then leave                    |
| US-015 | Classification | Reviewer-author  | Bot activity does not claim my attention                     |
| US-016 | Classification | Reviewer-author  | A re-requested review comes back to Needs me                 |
| US-017 | Notifications  | Reviewer-author  | KDE popup when an item starts needing me                     |
| US-018 | Notifications  | Reviewer-author  | Distinct sound per status class                              |
| US-019 | Notifications  | Reviewer-author  | One sound per poll, no floods                                |
| US-020 | Notifications  | Reviewer-author  | Respect Do Not Disturb                                       |
| US-021 | Notifications  | Reviewer-author  | Silent first run, one summary after suspend/offline          |
| US-022 | Filters        | Reviewer-author  | Silence whole classes of items (scope)                       |
| US-023 | Filters        | Reviewer-author  | Narrow the visible list (view filters)                       |
| US-024 | Filters        | Reviewer-author  | Filters persist and hidden items are always disclosed        |
| US-025 | Filters        | Reviewer-author  | Find an item by text                                         |
| US-026 | Item actions   | Reviewer-author  | Snooze an item                                               |
| US-027 | Item actions   | Reviewer-author  | Mute and unmute an item                                      |
| US-028 | Item actions   | Reviewer-author  | Copy an item's URL                                           |
| US-029 | Item actions   | Reviewer-author  | Copy the checkout command for a PR                           |
| US-030 | Data           | Reviewer-author  | Use my existing gh login and chosen host                     |
| US-031 | Data           | Reviewer-author  | Stay fresh without burning the rate limit                    |
| US-032 | Data           | Reviewer-author  | Widget backs off on rate limits and says so                  |
| US-033 | Data           | Reviewer-author  | Clear states for gh missing, logged out, offline, errors     |
| US-034 | Data           | Operator         | Inspect and repair state from the terminal                   |
| US-035 | Settings       | Reviewer-author  | Configure scope, polling, notifications and sounds           |

## Panel signal

### US-001: Needs-me badge

**As a** reviewer-author, **I want** the panel icon to show how many items need me, **so that** I know without opening anything whether I must act.

Acceptance criteria:

- AC-1: Given 3 visible needs-me items, when the snapshot loads, then the `vcs-merge` icon shows a badge reading `3`.
- AC-2: Given 0 needs-me items, when the snapshot loads, then no badge is shown.
- AC-3: Given 120 needs-me items, then the badge reads `99+`.

Edge cases:

- EC-1: Needs-me items that are all snoozed, muted or out of scope → no badge (silenced items never count).
- EC-2: The panel is vertical and narrow (the user's panel is on the left) → the badge stays within the icon bounds, readable at the panel width, and does not overflow onto the next applet.
- EC-3: The backend has failed but cached items exist → the badge shows the cached count, and the icon shows the error state from US-033 (dimmed).

### US-002: Changed dot and waiting ring

**As a** reviewer-author, **I want** to see whether anything changed and whether I have items waiting on others, **so that** I can tell "nothing new" from "things moved" at a glance.

Acceptance criteria:

- AC-1: Given at least one visible item with `changed = true`, then a small dot appears on the icon's top-right corner.
- AC-2: Given at least one visible waiting item, then a thin ring is drawn around the icon.
- AC-3: Given no changed and no waiting items, then the icon shows neither the dot nor the ring.

Edge cases:

- EC-1: Both a badge and a dot apply → the badge takes the top-right corner and the dot moves to the top-left. Neither overlaps the other.
- EC-2: The system color scheme switches between light and dark → the dot and ring recolor immediately with the theme colors.

### US-003: Pulse on new needs-me

**As a** reviewer-author, **I want** the icon to pulse when the needs-me count increases, **so that** a change catches my eye even with sound off.

Acceptance criteria:

- AC-1: Given the needs-me count goes from 1 to 2 after a poll, then the icon plays a short pulse animation, once.
- AC-2: Given the count stays the same or decreases, then no pulse plays.

Edge cases:

- EC-1: Global animation speed set to "instant" → no pulse; the badge updates without animation.
- EC-2: First (baseline) poll → no pulse.

### US-004: Tooltip summary

**As a** reviewer-author, **I want** a tooltip with counts and freshness, **so that** I can trust what the icon says.

Acceptance criteria:

- AC-1: Hovering the icon shows the title "Review Radar" and the text "3 need you · 2 changed · 5 waiting", plus "Updated 1 minute ago".
- AC-2: Given an error state, the tooltip adds the error line, for example "Offline — showing data from 14:02".

Edge cases:

- EC-1: No successful poll yet → the tooltip reads "Checking GitHub…".

## Popup list

### US-005: Sectioned list

**As a** reviewer-author, **I want** items grouped by status, **so that** what needs me is always on top.

Acceptance criteria:

- AC-1: Opening the popup shows sections in the fixed order *Needs me*, *Changed*, *Waiting on others*. Each header shows its count.
- AC-2: A section with zero items is not rendered.
- AC-3: Clicking a section header collapses or expands it. The state persists across popup openings and restarts.
- AC-4: Within a section, items are ordered by severity of their top reason (table order in `_spec.md`), then by most recent update.

Edge cases:

- EC-1: All sections are empty → a placeholder: "All clear", with "Nothing needs you right now".
- EC-2: All items are hidden by view filters → a placeholder: "No items match your filters", with a *Clear filters* button.

### US-006: Informative rows

**As a** reviewer-author, **I want** each row to tell me what, where and why, **so that** I can triage without opening it.

Acceptance criteria:

- AC-1: Each row shows a type icon (PR or issue), `owner/repo#number`, the title, one chip per reason ("CI failing", "Changes requested", …) and the relative update time.
- AC-2: A changed row shows a change summary line (for example "CI: running → failing") and a changed dot.
- AC-3: A draft PR (when drafts are in scope) shows a "Draft" chip.
- AC-4: A team-requested PR (when in scope) shows the chip "Team: @org/team".

Edge cases:

- EC-1: The title is longer than two lines → it is elided at the end of line two, and the full title shows in the tooltip.
- EC-2: The title contains HTML or markdown characters (`<b>`, `**`) → shown literally, never interpreted.
- EC-3: A very long repo name → elided in the middle, so `#number` stays visible.

### US-007: Open item

**As a** reviewer-author, **I want** one click to open the item, **so that** acting on it is immediate.

Acceptance criteria:

- AC-1: Clicking a row, or pressing Enter on a focused row, opens the item URL in the default browser.
- AC-2: The opened item becomes seen: its changed dot clears, `new_comment` and `assigned` reasons clear, and it moves to its new section after the next render.

Edge cases:

- EC-1: The item is merged or closed (terminal) → it opens, then it is removed from the list.

### US-008: Mark one item seen

**As a** reviewer-author, **I want** to mark an item seen without opening it, **so that** I can acknowledge a change quickly.

Acceptance criteria:

- AC-1: The row's hover action *Mark seen* (Space on a focused row) clears the item's changed flag, plus its `new_comment` and `assigned` reasons.
- AC-2: The badge, dot and ring update immediately, without waiting for the next poll.

Edge cases:

- EC-1: The item has a persistent needs-me reason (for example `ci_failing`) → it stays in *Needs me*; only the changed dot clears.
- EC-2: The item changes again later → it becomes changed again.
- EC-3: The item was in *Needs me* only for a new comment; after *Mark seen*, the next poll on unchanged GitHub data → it stays not changed, with no transition and no sound.
- EC-4: *Mark seen* while a poll is in progress → the acknowledgement is kept when that poll finishes.

### US-009: Mark all seen

**As a** reviewer-author, **I want** a single action to acknowledge everything, **so that** I can reset after a triage session.

Acceptance criteria:

- AC-1: Header button *Mark all as seen* marks every visible item seen. Items hidden by a view filter are excluded, and the confirmation tooltip says so ("Marked 6 seen · 3 hidden by filters not affected").
- AC-2: After it, the *Changed* section is empty and the icon's dot disappears.

Edge cases:

- EC-1: Nothing is changed → the button is disabled, with the tooltip "Nothing to mark".

### US-010: Popup sizing

**As a** reviewer-author, **I want** the popup big enough to show everything, **so that** I never miss information because it was cut.

Acceptance criteria:

- AC-1: The popup is 30 grid units wide. Its height fits its content.
- AC-2: When the content exceeds 75% of the screen height, the popup stops growing and the list scrolls vertically.
- AC-3: There is never a horizontal scrollbar. Long text wraps or elides as in US-006.

Edge cases:

- EC-1: The panel is at the left edge (vertical) → the popup opens next to the icon, fully on screen.
- EC-2: A small screen (≤ 768 px tall) → the 75% rule still applies, and the header and banners stay pinned above the scroll area.

## Classification

### US-011: Needs-me reasons

**As a** reviewer-author, **I want** each needs-me item to say exactly why, **so that** I know what action is expected.

Acceptance criteria:

- AC-1: A PR where I am a direct requested reviewer → *Needs me* with reason "Review requested".
- AC-2: My PR with `CHANGES_REQUESTED` → "Changes requested".
- AC-3: My PR whose last commit's checks are failing → "CI failing".
- AC-4: My PR with merge conflicts → "Conflict".
- AC-5: My PR approved, with checks green (or none), mergeable and not a draft → "Ready to merge".
- AC-6: An item I authored, reviewed or am assigned to, whose latest comment or review is by another human after my last seen → "New comment by @login".
- AC-7: An item newly assigned to me → "Assigned".

Edge cases:

- EC-1: `mergeable` is `UNKNOWN` → not "Conflict" and not "Ready to merge". It shows as *Waiting · Checking mergeability* until it resolves.
- EC-2: The repo has no CI (null rollup) → treated as no checks; "Ready to merge" can still apply.
- EC-3: Several reasons apply → all chips show, with the most severe first.
- EC-4: The latest comment is mine → no `new_comment`.

### US-012: Waiting reasons

**As a** reviewer-author, **I want** to see why an item is waiting, **so that** I know whom I am waiting on.

Acceptance criteria:

- AC-1: My PR with no decision → *Waiting · Awaiting review*.
- AC-2: My PR with checks pending → *Waiting · Checks running*.
- AC-3: A PR I reviewed that does not currently request me → *Waiting · Awaiting author*.
- AC-4: My issue, or an assigned item with nothing new → *Waiting · Open*.

### US-013: Change detection

**As a** reviewer-author, **I want** to see what changed since I last looked, **so that** I can catch up without rereading everything.

Acceptance criteria:

- AC-1: Given an item seen with checks "running", when a poll finds checks "failing", then the item is changed with the summary "CI: running → failing".
- AC-2: Changes to the review decision, mergeability, draft state, requested reviewers, latest comment or review, open/closed state, or status/reasons all mark the item changed.
- AC-3: A title edit alone does not mark it changed; the title just updates.

Edge cases:

- EC-1: A change happens and then reverts before I look (checks fail, then pass) → the fingerprint equals the seen fingerprint again, so the item is not changed.
- EC-2: A brand-new item after baseline (a new PR authored, a new review request) → changed, with the summary "New".

### US-014: Merged/closed lifecycle

**As a** reviewer-author, **I want** merged or closed items to show once, **so that** I learn the outcome and then the list cleans itself.

Acceptance criteria:

- AC-1: A tracked PR is merged → it appears in *Changed* with the chip "Merged" until I open it or mark it seen. Then it disappears.
- AC-2: A tracked issue or PR is closed without merge → the same, with the chip "Closed".

Edge cases:

- EC-1: The item is deleted, or I lose access (node lookup fails) → it is dropped silently.
- EC-2: A review request on a still-open PR is withdrawn → the item is dropped silently.
- EC-3: A closed item is reopened → it reappears with its current status and "Reopened" as the change summary.
- EC-4: An item briefly missing from GitHub search results, or around the 200-item cap, while it still involves me → nothing changes: no "New", no popup, its snooze or mute kept.

### US-015: Bots

**As a** reviewer-author, **I want** bot comments not to claim my attention, **so that** AI reviewers (coderabbit, greptile, …) do not spam *Needs me*.

Acceptance criteria:

- AC-1: The latest comment on my PR is by a `Bot` account → no `new_comment`. The item becomes *Changed* with "New comment by @coderabbitai[bot]".
- AC-2: A bot login added to *Bots treated as humans* in settings → its comments count as human (`new_comment`).

Edge cases:

- EC-1: The author is missing (deleted account, "ghost") → treated as non-human.

### US-016: Re-requested review

**As a** reviewer-author, **I want** a PR I already reviewed to come back when the author re-requests me, **so that** I do not miss the second round.

Acceptance criteria:

- AC-1: A PR I reviewed sits in *Waiting · Awaiting author*. When the author re-requests my review, then it moves to *Needs me · Review requested*, with a popup and a sound (US-017).

## Notifications

### US-017: Needs-me popup

**As a** reviewer-author, **I want** a KDE notification when an item starts needing me, **so that** I hear about review requests even with the popup closed.

Acceptance criteria:

- AC-1: A poll finds a new direct review request → a KDE notification "Review requested", with the body `acme/api#41 · Add retry to uploader`, the widget icon, and an *Open* button.
- AC-2: Clicking the notification or *Open* opens the URL and marks the item seen.
- AC-3: By default, changed-only and waiting transitions do not create popups.
- AC-4: With *Notify on Changed* enabled, a changed transition creates a popup titled by its change summary.

Edge cases:

- EC-1: More than 3 needs-me transitions in one poll → one popup: "5 items need you", whose action opens the widget popup.
- EC-2: The same condition persists across polls → no repeat popup.
- EC-3: The condition clears and recurs later (CI fails again after passing) → a new popup.

### US-018: Sound per status

**As a** reviewer-author, **I want** a distinct sound for each status class, **so that** I can tell by ear whether to act.

Acceptance criteria:

- AC-1: Defaults:
  - needs-me transition → system sound `message-attention`;
  - changed → `message-new-instant`;
  - waiting → `message-sent-instant`, **off** by default (every new PR, including those agents open, enters Waiting).
- AC-2: Each class can be turned off, set to another theme sound, or set to a custom audio file.
- AC-3: *Test* next to each setting plays the selected sound.

Edge cases:

- EC-1: The custom file is missing or unreadable → falls back to the class's default theme sound. The settings page shows "File not found".
- EC-2: `canberra-gtk-play` is not installed → sound controls are disabled, with "Install libcanberra to enable sounds". Popups still work.

### US-019: Coalesced sound

**As a** reviewer-author, **I want** at most one sound per poll, **so that** a busy poll does not sound like an alarm.

Acceptance criteria:

- AC-1: One poll yields 2 needs-me, 1 changed and 3 waiting transitions → exactly one sound, the needs-me sound.
- AC-2: One poll yields only changed and waiting transitions → one sound, the changed sound.

Edge cases:

- EC-1: The highest-priority class has its sound disabled → the next enabled class present in the poll plays. If none is enabled, no sound.

### US-020: Do Not Disturb

**As a** reviewer-author, **I want** the widget to respect DND, **so that** it never interrupts focus time.

Acceptance criteria:

- AC-1: With Plasma DND on, a needs-me transition plays no sound. The notification is still sent and lands in the notification history.
- AC-2: The badge, dot, ring and pulse still update.

Edge cases:

- EC-1: The DND state cannot be read → treated as off.

### US-021: Baseline and catch-up

**As a** reviewer-author, **I want** a silent first run and a single summary after being away, **so that** installing the widget or waking the laptop never floods me.

Acceptance criteria:

- AC-1: On the first poll for an account, the list fills with no popup, no sound, no pulse and no changed flags.
- AC-2: After a gap longer than `max(3 × full interval, 10 min)` since the last successful poll, all transitions of the next poll produce one popup "While you were away: 2 need you, 3 changed" and one sound.

Edge cases:

- EC-1: The state file is corrupt → it is moved aside, and the next poll is a silent baseline.
- EC-2: The active gh account changed → the first poll for the new account is a baseline. The old account's state is kept.

## Filters

### US-022: Scope (silencing)

**As a** reviewer-author, **I want** to choose what the widget tracks at all, **so that** noisy classes never reach me.

Acceptance criteria:

- AC-1: Settings → Scope offers these switches, with these defaults:
  - *Team review requests*: off;
  - *Draft PRs*: off;
  - *Items assigned to me*: on.
- AC-2: Settings → Scope also offers an *Excluded repos and orgs* list (entries like `acme` or `acme/legacy`).
- AC-3: An out-of-scope item never shows, counts, notifies or plays a sound.
- AC-4: The popup footer discloses silenced counts, for example "4 out of scope · 2 snoozed · 1 muted".

Edge cases:

- EC-1: An invalid exclusion entry (spaces, three path segments) → rejected inline with "Use owner or owner/repo".
- EC-2: A scope change → applied on the next poll. Newly in-scope items enter as baseline (no notification storm).

### US-023: View filters

**As a** reviewer-author, **I want** to narrow the list by type, relation, status, reason and repo/org, **so that** I can focus a triage session.

Acceptance criteria:

- AC-1: The filter menu offers multi-select groups:
  - Type (PRs, Issues);
  - Relation (Authored, Review requested, Reviewed, Assigned, Team);
  - Status (Needs me, Changed, Waiting);
  - Reason (each reason);
  - Repo/org (values present in the current data).
- AC-2: View filters change only the list. Counts on the icon, notifications and sounds are unaffected.
- AC-3: Section counts show `visible/total` when filtered (for example "Needs me 2/5").

Edge cases:

- EC-1: A filtered repo disappears from the data → the filter stays saved, and the menu shows it greyed with "(no items)".

### US-024: Persisted filters and the hidden banner

**As a** reviewer-author, **I want** my filters remembered but always disclosed, **so that** I never forget something is hidden.

Acceptance criteria:

- AC-1: View filters persist across popup openings and plasmashell restarts.
- AC-2: While any view filter hides items, a banner shows "7 hidden by filters · Clear". *Clear* resets all view filters.

Edge cases:

- EC-1: Filters are active but hide nothing → no banner. The filter button still shows an active-state indicator.

### US-025: Text search

**As a** reviewer-author, **I want** to type to find an item, **so that** I can jump to a specific PR.

Acceptance criteria:

- AC-1: Typing in the search field filters rows whose title, repo, `#number` or author contains the text. Matching is case-insensitive.
- AC-2: Typing while the popup is focused moves focus to the search field.

Edge cases:

- EC-1: The search text is not persisted; it is cleared when the popup closes. Other view filters persist.

## Item actions

### US-026: Snooze

**As a** reviewer-author, **I want** to snooze an item, **so that** it stops bothering me until a better time.

Acceptance criteria:

- AC-1: Row menu → Snooze offers *1 hour*, *4 hours*, *Tomorrow (09:00)* and *Until it changes*.
- AC-2: A snoozed item is hidden and silenced until expiry.
- AC-3: On expiry, it returns as changed ("Snooze ended").

Edge cases:

- EC-1: *Until it changes*, and the item changes → it returns as changed with the change summary.
- EC-2: A snoozed item is merged or closed → it returns once as "Merged" or "Closed" in *Changed*.
- EC-3: Snooze expires while the machine sleeps → the item returns on the first poll after resume, as part of the catch-up summary.

### US-027: Mute and unmute

**As a** reviewer-author, **I want** to mute an item indefinitely, **so that** a PR I do not care about never shows again.

Acceptance criteria:

- AC-1: Row menu → *Mute* hides and silences the item.
- AC-2: Settings → Muted lists muted items (repo#number · title) with *Unmute*.

Edge cases:

- EC-1: A muted item is merged or closed → it is dropped from the muted list silently.

### US-028: Copy URL

**As a** reviewer-author, **I want** to copy an item's URL, **so that** I can paste it in chat or in an agent prompt.

Acceptance criteria:

- AC-1: Row menu → *Copy link* puts the item URL on the clipboard. The popup shows a transient "Link copied" inline message.

### US-029: Copy checkout command

**As a** reviewer-author, **I want** to copy the checkout command for a PR, **so that** I can review it locally fast.

Acceptance criteria:

- AC-1: Row menu → *Copy checkout command* (PRs only) copies `gh pr checkout 41 -R acme/api`.

Edge cases:

- EC-1: The item is an issue → the action is absent (not disabled).
- EC-2: The host is not github.com → the copied command uses the full URL, for example `gh pr checkout https://ghe.acme.io/acme/api/pull/41`.

## Data and resilience

### US-030: Existing gh login and host

**As a** reviewer-author, **I want** the widget to use my gh login, **so that** there is no token setup.

Acceptance criteria:

- AC-1: With `gh` logged in on github.com, the widget shows that account's items with no configuration.
- AC-2: Settings → General → *GitHub host* (default `github.com`) selects another host for this instance.
- AC-3: The popup footer shows `@login on host`.

Edge cases:

- EC-1: The host is set but gh has no login for it → the `gh_unauthenticated` state shows `gh auth login --hostname ghe.acme.io`.
- EC-2: Two widget instances on the same account → each keeps its own seen, snooze, mute and notifications; marking seen in one does not affect the other, and neither repeats the other's notifications.

### US-031: Fresh yet cheap

**As a** reviewer-author, **I want** near-real-time updates within a small slice of my rate limit, **so that** the widget never hurts my other tools.

Acceptance criteria:

- AC-1: With defaults, a new review request appears within 60 s when GitHub reports it through notifications, and within 3 min otherwise.
- AC-2: An idle hour with no GitHub activity consumes at most about 280 GraphQL points. Notification checks that return "not modified" consume none.

Edge cases:

- EC-1: The notifications endpoint is unavailable for this token → updates rely on the full interval only. Settings → General shows "Fast checks unavailable for this login; updating every 3 min".
- EC-2: More than 50 items in a set → pages are loaded up to 200. Beyond that, the footer says "Showing 200 of 260 authored PRs".

### US-032: Rate-limit backoff

**As a** reviewer-author, **I want** the widget to slow down near rate limits and tell me, **so that** it never locks me out of GitHub.

Acceptance criteria:

- AC-1: When fewer than 500 GraphQL points remain, polling slows to at least every 10 min until the reset. The footer shows "Low API budget — slowing down until 18:40".
- AC-2: When the limit is exhausted, the banner shows "GitHub rate limit reached — resumes at 18:40". The refresh button is disabled until then.
- AC-3: On a secondary rate limit, the widget waits as GitHub instructs, then doubles its interval (max 30 min) until a success.

### US-033: Error states

**As a** reviewer-author, **I want** clear guidance when something is wrong, **so that** I can fix it myself.

Acceptance criteria:

- AC-1: `gh` is not installed → the popup placeholder "GitHub CLI not found", with "Install the gh package". The icon is dimmed.
- AC-2: Not logged in → "Not signed in to GitHub", with a copyable `gh auth login`.
- AC-3: Offline → the cached list stays visible, under a banner "Offline — showing data from 14:02".
- AC-4: Any other API error → banner "GitHub error: <message>", with *Retry*.

Edge cases:

- EC-1: The backend crashes or prints invalid output → banner "Review Radar backend failed — see logs" with *Retry*. The last good list stays.
- EC-2: The error clears → the banner disappears on the next successful poll. No notification storm follows: transitions are diffed against the last good state, using catch-up rules if the gap was long.

### US-034: Operator inspection and repair

**As an** operator, **I want** to query and fix the widget's state from a shell, **so that** I can debug a wrong classification without the UI.

Acceptance criteria:

- AC-1: `radar.py poll --host github.com --dry-run` prints the full snapshot JSON, including reasons and the rate budget, without writing state or emitting events.
- AC-2: `radar.py state --host github.com` prints the stored state per item.
- AC-3: `radar.py act --host github.com reset` deletes the state for that account. The next poll is a silent baseline.

### US-035: Settings pages

**As a** reviewer-author, **I want** clear settings pages, **so that** I can tune the widget without editing files.

Acceptance criteria:

- AC-1: Pages and their contents:
  - *General*: host, notification check interval, full refresh interval;
  - *Scope*: switches, exclusions, bots treated as humans;
  - *Notifications*: popups per class, sound per class with picker and test;
  - *Muted*: the muted list.
- AC-2: Interval fields enforce their ranges (60–600 s and 120–3600 s), with inline hints about API usage ("≈ 280 API points per hour").

Edge cases:

- EC-1: A full interval below 120 s typed by hand in the config file → clamped to 120 s by the backend.
