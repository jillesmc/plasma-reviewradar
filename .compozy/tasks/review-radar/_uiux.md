# UI/UX Change Map: Review Radar

This document lists every UI surface the widget touches: what each surface is, its states, and how it maps to production components. There are no named visual references (artboards). The visual language is the Plasma/Breeze system theme, and screenshots from `pw screenshots` serve as the post-implementation record.

Companions:

- `_spec.md` Part I is the behavior authority.
- `_user_stories.md` supplies the states, from its ACs and ECs.
- `_dx.md` is the non-UI half of the surface: the snapshot fields every state below reads.

## Design constraints (apply to every surface)

- **Theme only**. Every color comes from `Kirigami.Theme`, every size from `Kirigami.Units`, and every font from `Kirigami.Theme.defaultFont` / `smallFont`. No hex colors, no literal pixel sizes, no literal durations. `pw check` theme lint enforces this. `// pw-ignore` is allowed only with a comment saying why.
- **Signal palette** (semantic → theme role):

  | Signal | Theme role |
  | --- | --- |
  | Needs me (badge, section accent, chip) | `Kirigami.Theme.negativeTextColor` (badge background via `BadgeOverlay` default highlight; chip border/text negative) |
  | Changed (dot, chip) | `Kirigami.Theme.neutralTextColor` |
  | Waiting (ring, chip) | `Kirigami.Theme.disabledTextColor` |
  | Ready to merge chip | `Kirigami.Theme.positiveTextColor` |
  | Merged / Closed chips | `positiveTextColor` / `disabledTextColor` |
  | Error / offline banner | `Kirigami.InlineMessage` types `Error` / `Warning` |
  | Hidden-by-filters banner | `Kirigami.InlineMessage` type `Information` |

- **Spacing** (Kirigami units only, compact enough for a panel popup):
  - one leading column: the section chevron sits in a `smallMedium`-wide box, so section names start on the same column as the rows' text (the type icon is `smallMedium`); header title, search field, rows and footer share the popup's `smallSpacing` margins;
  - one trailing column, flush with the right edge like the section counts: the relative time and the changed dot, replaced on hover or keyboard focus by the *Mark seen* and *More* buttons (no reserved empty gap, and the title never reflows because the column is always the buttons' width; a row is never shorter than the buttons);
  - row rhythm: theme `ItemDelegate` padding, `smallSpacing` between icon, text and trailing column, `smallSpacing / 2` between the text lines, plus `smallSpacing / 2` above the chips;
  - chips: `smallSpacing` horizontal and `smallSpacing / 2` vertical padding inside a 1-px border, `smallSpacing` apart;
  - sections: every section after the first gets `largeSpacing` above its header, outside its hover background, so sections read as groups;
  - banners and the search field: a `smallSpacing` column under the header, `smallSpacing` above the list; the list has `smallSpacing` top and bottom margins; long texts elide (repo middle, title after 2 lines, change and footer lines right) instead of crowding.
- **Truthful UI**:
  - A never-loaded state shows a busy indicator, never zero counts.
  - Cached data shown during an error always carries its timestamp.
  - The checkout action is **absent** on issues.
  - Sound controls are **disabled with a reason** when `canberra-gtk-play` is missing, because the user can fix that.
  - A team chip appears only when the team is known.
- **Never color alone**. Every status signal pairs color with text (section header, chip label, badge number) or with shape (the dot and ring are explained in the tooltip).
- **Motion**:
  - Pulse: scale 1.0 → 1.15 → 1.0, 3 cycles of `Kirigami.Units.longDuration`.
  - Section collapse: height `Kirigami.Units.shortDuration`.
  - Row insert/remove: `ListView` `add`/`remove` transitions with `Kirigami.Units.longDuration` opacity and y.
  - All of these are 0 when the global animation speed is "instant".
- **Keyboard**:
  - The popup takes focus on open. The search field is first, then the rows.
  - Up/Down move between rows across sections.
  - Enter opens the row. Space marks it seen. The Menu key or Shift+F10 opens the row menu.
  - Ctrl+R refreshes. Ctrl+Shift+A marks all seen. Esc clears the search, then closes the popup.
- **Copy**: English, sentence case, no trailing periods in labels. The backend sends only codes and parameters (`reasons`, `change`, `error`, `summary`). All wording lives in one pure `contents/ui/labels.js`, through `i18n()`/`i18np()`, so there is a single source of truth that can be translated. Times and dates are formatted with `Qt.locale()` (12/24 h follows the user's locale).

## Surface map

| #   | Surface | Kind | Core change | Stories |
| --- | --- | --- | --- | --- |
| S1  | Compact indicator (panel icon) | new | `vcs-merge` icon with badge, changed dot, waiting ring, pulse, dimmed error state | US-001–US-004, US-033 |
| S2  | Popup header | new | Title, account/host, refresh, mark-all-seen, filter, settings | US-009, US-023, US-030, US-034 |
| S3  | Banners area | new | Error / rate-limit / offline / hidden-by-filters inline messages | US-024, US-032, US-033 |
| S4  | Search field | new | Type-to-filter | US-025 |
| S5  | Section list | new | Needs me → Changed → Waiting, collapsible, counts | US-005, US-010, US-023 |
| S6  | Item row | new | Type icon, repo#n, title, chips, change line, time; hover actions; context menu | US-006–US-008, US-011–US-016, US-026–US-029 |
| S7  | Filter menu | new | Multi-select groups, scope shortcut | US-023, US-024 |
| S7b | Sort menu | new | Five exclusive orders inside each section | ADJUST1 |
| S8  | Footer | new | Freshness, API budget, silenced counts, truncation | US-022, US-031, US-032 |
| S9  | Placeholders | new | All clear, no matches, gh missing, signed out, first load | US-005, US-033 |
| S10 | KDE notification | new | Per-item and summary popups with Open action | US-017, US-021 |
| S11 | Config: General | modify (template page) | Host, intervals with API hints, fast-check status | US-030, US-031, US-035 |
| S12 | Config: Scope | new | Switches, exclusions, bots as humans | US-015, US-022 |
| S13 | Config: Notifications | new | Popups per class; sound per class with picker and test | US-017–US-020 |
| S14 | Config: Muted | new | Muted list with Unmute | US-027 |

### S1. Compact indicator

- **Today**: the template icon plus text (`contents/ui/main.qml:62-110`, the template's compactRepresentation). It is replaced.
- **Change**:
  - `Kirigami.Icon` `vcs-merge` sized to the panel thickness.
  - `WorkspaceComponents.BadgeOverlay` with the needs-me count.
  - A dot `Rectangle` (radius = width/2, `Kirigami.Units.smallSpacing * 2` square) in `neutralTextColor`.
  - A ring `Shape` arc stroke of `Kirigami.Units.smallSpacing / 2`, in `disabledTextColor`.
  - Pulse `SequentialAnimation` on scale.
  - `MouseArea`: left click toggles the popup, middle click forces a refresh.
- **States to design**:
  - loading (no snapshot yet): icon at 50% opacity plus a `PlasmaComponents.BusyIndicator` overlay at small size (US-004.EC-1);
  - idle, nothing tracked: plain icon;
  - waiting only: ring;
  - changed: dot;
  - needs me N: badge, `99+` cap (US-001.AC-3);
  - badge with dot: the dot moves top-left (US-002.EC-1);
  - pulse (US-003);
  - error with cache: icon at 60% opacity, badge kept (US-001.EC-3);
  - error with no cache: icon at 60% opacity plus a small `dialog-warning` emblem;
  - vertical narrow panel: badge scaled to the icon (US-001.EC-2);
  - desktop (planar) form factor: the same compact representation at 2× icon size.
- **Artboard**: none — no named visual reference.

### S2. Popup header

- **Today**: none.
- **Change**: a `PlasmaExtras.PlasmoidHeading` containing:
  - a title `Kirigami.Heading` level 3, "Review Radar";
  - a subtitle in small font: `@octocat · github.com`;
  - `PlasmaComponents.ToolButton`s, icon-only with tooltips:
    - `view-refresh` "Refresh (Ctrl+R)", which turns into a spinning busy indicator while polling;
    - `checkmark` "Mark all as seen (Ctrl+Shift+A)";
    - `view-sort` "Sort", whose tooltip names the current order ("Sort: Priority"); it opens the S7b sort menu;
    - `view-filter` "Filters", which shows an active-state dot when any view filter is set;
    - `configure` "Settings".
- **States to design**:
  - refreshing;
  - refresh disabled, with the tooltip "Rate limit — resumes at 18:40" (US-032.AC-2);
  - mark-all disabled, "Nothing to mark" (US-009.EC-1);
  - filter active (US-024.EC-1);
  - account unknown (subtitle hidden).
- **Artboard**: none — no named visual reference.

### S3. Banners area

- **Change**: a column of `Kirigami.InlineMessage` items, pinned under the header (outside the scroll area, US-010.EC-2), at most one per kind:
  - error (`Error` type), with a *Retry* action for `api_error` and `backend_crashed`;
  - offline or rate-limit (`Warning`);
  - hidden by filters (`Information`, with a *Clear* action);
  - transient "Link copied" / "Command copied" (`Positive`, auto-hides after 3 s).
- **States to design**: each banner kind on its own and stacked, from US-024.AC-2, US-032.AC-1–3, US-033.AC-3–4, US-033.EC-1 and US-028.AC-1.
- **Artboard**: none — no named visual reference.

### S4. Search field

- **Change**: a `PlasmaExtras.SearchField` above the list, with placeholder "Search items". Typing anywhere in the popup focuses it (US-025.AC-2). The text is cleared on popup close (US-025.EC-1).
- **States to design**: empty, typing, and no matches (S9 "No items match").
- **Artboard**: none — no named visual reference.

### S5. Section list

- **Change**:
  - A `PlasmaComponents.ScrollView` with `ScrollBar.horizontal.policy: ScrollBar.AlwaysOff`.
  - Inside it, a `ListView` whose model is the visible items in snapshot order, with sections by `section` and a `section.delegate` header.
  - Each section header shows the localized name, the count `N` or `visible/total`, and a chevron. It is clickable and collapses the section.
- **Sizing** (US-010):
  - fullRepresentation `Layout.preferredWidth: Kirigami.Units.gridUnit * 30`;
  - `Layout.preferredHeight` = header + banners + search + list content + footer;
  - `Layout.maximumHeight: Screen.height * 0.75`.
- **States to design**:
  - one section;
  - all three sections;
  - collapsed and expanded (US-005.AC-3);
  - filtered counts (US-023.AC-3);
  - long list scrolling (US-010.AC-2);
  - 100+ items (scale; `ListView` delegates are recycled).
- **Artboard**: none — no named visual reference.

### S6. Item row

- **Change**: a `PlasmaComponents.ItemDelegate` built as an inline component, using ids rather than `parent.parent` (the System Glance pattern). Its layout is a `RowLayout`:
  - a type icon (all verified in Breeze): `vcs-merge-request` for an open PR, `vcs-merge` for a merged PR, `data-information` for an issue, and `dialog-cancel` for closed;
  - a `ColumnLayout` holding:
    1. `owner/repo#41` in small font, middle-elided;
    2. the title, `wrapMode: Text.Wrap`, `maximumLineCount: 2`, `elide: Text.ElideRight`, `textFormat: Text.PlainText`;
    3. a chips `Flow` of small labels, each with a 1-px theme-colored border and text;
    4. an optional change line in small font, `neutralTextColor`, prefixed "Changed:";
  - on the right, the relative time in small font ("3m", "2h", "Yesterday") and a changed dot.
- **Hover/focus actions**: `ToolButton`s *Mark seen* (`checkmark`) and *More* (`overflow-menu`).
- **Context menu** (`PlasmaExtras.Menu`):
  - Open;
  - Mark seen (`checkmark`) on a changed row, or *Mark as unseen* (`mail-mark-unread`) on a seen row: the item shows as changed again with the line "Marked as unseen", silently, until it is seen (`act unseen`);
  - a titled *Snooze* section with 1 hour / 4 hours / Tomorrow (09:00) / Until it changes (`PlasmaExtras.Menu` has no submenus, so the four choices sit under a section header);
  - Copy link;
  - Copy checkout command (PR only, absent otherwise);
  - separator;
  - Mute.
- **Tooltip**: the full title, `author`, `updatedAt` as an absolute local time, and all reason labels.
- **States to design**:
  - needs me with chips (US-011);
  - changed with change line (US-013);
  - marked as unseen (change line "Marked as unseen", changed dot);
  - waiting (US-012);
  - draft chip (US-006.AC-3);
  - team chip (US-006.AC-4);
  - terminal Merged/Closed (US-014);
  - bot change (US-015.AC-1);
  - long title (US-006.EC-1);
  - literal markup (US-006.EC-2);
  - long repo (US-006.EC-3);
  - hover, focus, pressed;
  - removing (animation after open or mark seen; US-007.AC-2).
- **Artboard**: none — no named visual reference.

### S7. Filter menu

- **Change**: a `PlasmaExtras.Menu` with checkable groups:
  - Type: PRs, Issues;
  - Relation: Authored, Review requested, Reviewed, Assigned, Team;
  - Status: Needs me, Changed, Waiting;
  - Reason: every code present in the data;
  - Repository: owners and repos present, plus saved but absent values shown greyed with "(no items)" (US-023.EC-1).
  - At the bottom: *Clear filters* and *Scope settings…*, which opens S12.
- **States to design**: no filters, some filters, a stale saved repo value.
- **Artboard**: none — no named visual reference.

### S7b. Sort menu

- **Change**: a `PlasmaComponents.Menu` opened from the header's `view-sort` button (next to the filter button), with five exclusive checkable items, the current one checked:
  - *Priority* (default): reason severity, then most recent update — the backend's order;
  - *Most recent activity*: `updatedAt` descending;
  - *Waiting longest*: `updatedAt` ascending;
  - *Repository (A–Z)*: case-insensitive, then most recent within a repository;
  - *Newest created*: `createdAt` descending, then number descending.
- The sections stay fixed (Needs me → Changed → Waiting on others); only the rows inside each one move. The choice persists in `sortOrder`. Wording lives in `labels.js` (`sortText`, `sortButtonText`); the sort itself is `Filters.sorted()`.
- The button has the accessible name "Sort", the description and tooltip "Sort: <order>", and is reachable like the other header buttons.
- **States to design**: each order checked; the button pressed while the menu is open.
- **Artboard**: none — no named visual reference.

### S8. Footer

- **Change**: a small-font `RowLayout`:
  - left: `Updated 1 min ago`, and on hover `API 4 876/5 000 · next check 18:04`;
  - right: silenced counts "3 out of scope · 1 snoozed" (zero counts left out), where each count is clickable and opens the relevant settings page or the snoozed list;
  - a truncation line when `truncated` is non-empty ("Showing 200 of 260 authored PRs");
  - a low-budget line in `neutralTextColor` (US-032.AC-1).
- **States to design**: fresh, stale (with error), low budget, truncated, nothing silenced (counts hidden).
- **Artboard**: none — no named visual reference.

### S9. Placeholders

- **Change**: `PlasmaExtras.PlaceholderMessage` in place of the list:

  | State | Icon | Text | Explanation | Action |
  | --- | --- | --- | --- | --- |
  | First load | — | "Checking GitHub…" (BusyIndicator) | — | — |
  | All clear | `checkmark` | "All clear" | "Nothing needs you right now" | — |
  | No matches | `view-filter` | "No items match your filters" | — | *Clear filters* |
  | gh missing | `dialog-error` | "GitHub CLI not found" | "Install the gh package" | — |
  | Signed out | `dialog-password` | "Not signed in to GitHub" | `gh auth login --hostname github.com` | *Copy command* |
  | Error, no cache | `dialog-warning` | "Could not reach GitHub" | the error message | *Retry* |

- **States to design**: each row above. Sources: US-004.EC-1, US-005.EC-1–2, US-033.AC-1–2 and US-033.EC-1.
- **Artboard**: none — no named visual reference.

### S10. KDE notification

- **Change**: a `Notification` from `org.kde.notification` with componentName `plasma_workspace`, eventId `notification` and iconName `vcs-merge`.
  - Per-item: the title is the reason label, the body is `acme/api#41 · Add retry to uploader`, the default action and the *Open* action open the URL and send `act seen`, and urgency is `NormalUrgency`.
  - Summary: the title is "5 items need you" or "While you were away", and the default action opens the widget popup (`Plasmoid.expanded = true`).
- **States to design**: per-item, summary, catch-up summary, and during DND (sent silently; Plasma stores it in history). Sources: US-017, US-020 and US-021.
- **Artboard**: none — no named visual reference.

### S11. Config: General

- **Today**: `contents/ui/configGeneral.qml:1-30`, which has the template's interval and showText fields. It is replaced.
- **Change**: a `KCM.SimpleKCM` with a `Kirigami.FormLayout`:
  - *GitHub host* `TextField` (`cfg_ghHost`);
  - *Fast check every* `SpinBox` 60–600 s (`cfg_notificationsInterval`);
  - *Full refresh every* `SpinBox` 120–3600 s (`cfg_fullInterval`), with a hint label computed as `≈ round(cost × 3600 / fullInterval)` API points per hour, where `cost` is the last snapshot's `rate.lastCost` (14 before the first full run);
  - an inline message when the last snapshot warned `notifications_unavailable` (US-031.EC-1).
- **States to design**: default, an out-of-range input being corrected, fast checks unavailable.
- **Artboard**: none — no named visual reference.

### S12. Config: Scope

- **Change**: a `KCM.SimpleKCM` containing:
  - switches *Team review requests*, *Draft PRs* and *Items assigned to me*;
  - an *Excluded repos and orgs* editable list (TextField + Add, list rows with remove), validated with `^[A-Za-z0-9-]+(/[A-Za-z0-9._-]+)?$` and the inline error "Use owner or owner/repo" (US-022.EC-1);
  - a *Bots treated as humans* editable list, accepting logins such as `renovate[bot]`.
- **States to design**: empty lists, populated lists, invalid entry.
- **Artboard**: none — no named visual reference.

### S13. Config: Notifications

- **Change**: three groups (*Needs me*, *Changed*, *Waiting on others*). Each group has:
  - a *Show notification* switch;
  - a *Play sound* switch (default on for *Needs me* and *Changed*, off for *Waiting on others*);
  - a source `ComboBox` listing every installed system theme sound, filled on page open by `radar.py list-sounds` (the KDE sound theme first, then Ocean, then freedesktop; deduplicated, by id). Known ids have a label ("Attention", "New message", "Bell", …); any other reads as its file name in words ("Phone incoming call"). Until the list arrives, or when nothing is installed, the built-in ten Ocean sounds are offered. A stored source missing from the list (hand-edited id, custom file) stays listed and selected. Then "Custom file…", which opens a `FileDialog` filtered to `*.oga *.ogg *.wav *.flac`, starting in the current custom file's folder, else the sound theme's `stereo` folder, else `/usr/share/sounds`;
  - a *Test* button (`media-playback-start`): previews the selected sound at once.
  - At the bottom, the info line "Sounds are muted while Do Not Disturb is on".
- **States to design**:
  - default;
  - theme list loaded (dozens of sounds) and not yet loaded (built-in ten);
  - custom file OK;
  - custom file not found (US-018.EC-1);
  - player missing, so all sound controls are disabled with "Install libcanberra to enable sounds" (US-018.EC-2).
- **Artboard**: none — no named visual reference.

### S14. Config: Muted

- **Change**: a list of muted items (`repo#number · title`), each with an *Unmute* button. Empty state: "No muted items". The data comes from `radar.py state` (filtered to muted) when the page opens.
- **States to design**: empty, populated, and unmute in progress (the row disappears).
- **Artboard**: none — no named visual reference.

## Component plan (design → production mapping)

### Rules

- Compose only from what ships with Plasma 6, Kirigami and KF6. No third-party QML.
- `main.qml` holds the root `PlasmoidItem`, the Ticker, the Backend source, the Notifier and the SoundPlayer. Visual pieces live in sibling files under `contents/ui/`:
  - `CompactIndicator.qml`, `FullView.qml`, `ItemRow.qml`, `ItemMenu.qml`, `SectionHeader.qml`, `FilterMenu.qml`, `SortMenu.qml`, `Footer.qml`;
  - `configGeneral.qml`, `configScope.qml`, `configNotifications.qml`, `configMuted.qml`.
- View filtering runs in QML over the snapshot `items` (a pure JS function in `contents/ui/filters.js`). The backend never sees view filters, except through the `seen-all --except` ids.
- Config pages are registered in `contents/config/config.qml`: General, Scope, Notifications, Muted.

### New shared primitives

None. Chips are a small inline component in `ItemRow.qml`: a `Rectangle` with a theme-colored border and a `PlasmaComponents.Label`. Kirigami offers `Kirigami.Chip`, but it is interactive and oversized for a read-only tag, which justifies the inline component.

### New domain components

| Component | Composed from | Used by |
| --- | --- | --- |
| `CompactIndicator` | `Kirigami.Icon`, `WorkspaceComponents.BadgeOverlay`, `Rectangle`, `QtQuick.Shapes` | S1 |
| `FullView` | `PlasmaExtras.Representation`, `PlasmoidHeading`, `Kirigami.InlineMessage`, `PlasmaExtras.SearchField`, `PlasmaComponents.ScrollView`, `ListView`, `PlasmaExtras.PlaceholderMessage` | S2–S5, S8, S9 |
| `ItemRow` | `PlasmaComponents.ItemDelegate`, `Kirigami.Icon`, `PlasmaComponents.Label`, `Flow`, `PlasmaExtras.Menu`, `KQuickControlsAddons.Clipboard` | S6 |
| `FilterMenu` | `PlasmaExtras.Menu`, `PlasmaExtras.MenuItem` (checkable) | S7 |
| `SortMenu` | `PlasmaComponents.Menu`, checkable `MenuItem`s in an exclusive `ButtonGroup` | S7b |
| `Notifier` (non-visual) | `org.kde.notification` `Notification`, `NotificationAction` | S10 |
| `SoundPlayer` (non-visual) | `P5Support.DataSource` executable running `canberra-gtk-play` | S13 test button, poll events |

### Signal & state mapping

| Signal / state | Primitive | Theme token |
| --- | --- | --- |
| Needs-me badge | `BadgeOverlay` | default (highlight) |
| Changed dot | `Rectangle` | `Kirigami.Theme.neutralTextColor` |
| Waiting ring | `Shape` / `ShapePath` stroke | `Kirigami.Theme.disabledTextColor` |
| Needs-me chip | inline Chip | `negativeTextColor` border and text |
| Waiting chip | inline Chip | `disabledTextColor` |
| Ready / Merged chip | inline Chip | `positiveTextColor` |
| Changed line | `PlasmaComponents.Label` small | `neutralTextColor` |
| Error banner | `Kirigami.InlineMessage` | type `Error` |
| Offline / rate banner | `Kirigami.InlineMessage` | type `Warning` |
| Hidden banner | `Kirigami.InlineMessage` | type `Information` |
| Copied toast | `Kirigami.InlineMessage` | type `Positive` |
| Dimmed error icon | `Kirigami.Icon` opacity 0.6 | — |
