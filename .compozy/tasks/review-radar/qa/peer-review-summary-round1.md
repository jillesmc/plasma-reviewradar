# Peer Review Summary — Round 1

- Reviewer: claude (claude-opus-5-5), findings in `qa/peer-review-findings-round1-claude.md`
- Verdict: **BLOCKED** (6 blockers, 16 nits)
- Rounds authorized: 1 (default: one reviewer, one round). The review ends here; the fixes were not re-reviewed.

## Blockers — all verified and incorporated

| ID | Verified | Fix | Files changed |
| --- | --- | --- | --- |
| B-001 Mark seen re-marks changed | yes — fingerprint included status/reasons that depend on `seenAt` | Fingerprint now holds GitHub facts only; new UT-098, UT-099; US-008.EC-3 | `_spec.md` (Changed rule, Core Interfaces, Invariant 6), `_tests.md`, `_user_stories.md` |
| B-002 Lock scope, watchdog, ordering | yes — lock scope and result ordering undefined | Two-phase poll (no lock during network), 25 s backend deadline, 45 s watchdog, monotonic `seq` ignored when stale, explicit at-most-once delivery; `act` never touches the network; UT-104, UT-107, IT-022, IT-023; US-008.EC-4 | `_spec.md` (System Architecture, Safety Invariants 1–5), `_dx.md`, `_tests.md`, `_slices.md`, ADR-002 |
| B-003 State cannot rebuild snapshots | yes — state lacked author, updatedAt, draft, teams, latest comment | Persist the normalized classifier input `node`; `classify` runs over it for poll and act; IT-024 | `_spec.md` (Data Models, Core Interfaces), `_dx.md` |
| B-004 Backend emits text | yes — violates `SKILL.md` rule "Backends … never decide … formatting" and `references/backend.md` Contract 4 | Backend returns codes and parameters (`reasons[]` objects, `change` object, `error` with `cachedAt`/`retryAt`/`detail`, `summary` with kind and counts, popups by transition); all wording in `contents/ui/labels.js` via `i18n`/`i18np`, times via `Qt.locale()`; UT-105 | `_spec.md`, `_dx.md` (Reason/Change codes, Errors), `_uiux.md` (Copy rule), `_tests.md`, ADR-002 |
| B-005 Shared state with per-instance settings | yes | **Operator decision (2026-12-23): each instance is independent** — state file per `host-login-instance`, `--instance` = `Plasmoid.id`; `scopeHash` stored so scope widening enters as baseline; IT-025; US-030.EC-2 | `_spec.md` (Account, Data Models, Invariant 11, Risks), `_dx.md`, `_tests.md`, `_user_stories.md`, ADR-002 |
| B-006 Search flapping re-announces | yes | Node lookup decides relations (author, reviewRequests, assignees); 3-day tombstone `orphanSince` keeps seen/notified/snooze/mute; absence ignored for truncated relations; UT-100, UT-101; US-014.EC-4 | `_spec.md` (Lifecycle, Invariant 10), `_tests.md`, `_user_stories.md` |

## Nits

| ID | Action |
| --- | --- |
| N-001 `-f query=@file` | Fixed: `-F`; UT-109 |
| N-002 viewer per tick costs points | Fixed: `gh auth status --json`; UT-090 rewritten |
| N-003 S1+S2 polls every 60 s | Fixed: minimal full-interval gate moved into S1 |
| N-004 cost 14, not 12 | Fixed: budget ≈ 280/h (≈ 6%), worst ≈ 840/h; hint uses `rate.lastCost` |
| N-005 exit-0 deviation | Fixed: recorded in ADR-002 and API Endpoints |
| N-006 shell quoting | Fixed: `shq()` rule; UT-106 |
| N-007 missing Qt imports | Fixed: `QtQuick.Shapes`, `QtQuick.Dialogs`, `QtQuick.Window` listed |
| N-008 `RADAR_FAKE_SCENARIO` undocumented | Fixed: added to `_dx.md` hooks |
| N-009 test ownership overlap | Fixed: each test in exactly one slice (checked by script) |
| N-010 no `lastManualAt` | Fixed: `full.lastManualAt` in state |
| N-011 catch-up on self-imposed backoff | Fixed: measured from the last tick attempt; UT-102 |
| N-012 summaries vs `notify*` | Fixed: summaries count only popup-enabled classes; UT-103 |
| N-013 `counts.changed` ambiguous | Fixed: `counts.anyChanged` added; UT-108 |
| N-014 reset lock, XDG | Fixed: `reset` takes the lock; `${XDG_STATE_HOME:-~/.local/state}` |
| N-015 403 precedence | Fixed: secondary limit checked first; UT-110 |
| N-016 E2E-009 pollutes real state | Fixed: temporary `RADAR_STATE_DIR` exported and unset |

## Other operator decision in this round

- Waiting sound **off** by default (was on); needs-me and changed stay on. Files: `_spec.md`, `_dx.md` (`soundWaiting=false`), `_uiux.md` S13, `_user_stories.md` US-018.AC-1, `_tests.md` UT-036, ADR-004, `_overview.md`.

## Deferred

- Notification object lifetime and actions on notifications restored from history: implementation note in S4 (`_spec.md` Known Risks).
- Keep every executable-engine call behind one `run()` function (references/backend.md advice): implementation note.
- `gh pr checkout <url>` on GHE hosts with several remotes: confirm in S6 E2E.

## Open

None. The fixes were not re-reviewed (round limit 1).
