# Review Radar

Tracks your GitHub pull requests, review requests and issues, and tells you what needs you

A KDE Plasma 6 widget, also packaged for Plasma 5.27. It follows your system
theme, colors, fonts, icons and locale.

<!-- pw:screenshots -->
| Light theme | Dark theme |
| --- | --- |
| ![Light theme](docs/screenshots/full-light.png) | ![Dark theme](docs/screenshots/full-dark.png) |

| In a panel | Settings |
| --- | --- |
| ![In a panel](docs/screenshots/panel.png) | ![Settings](docs/screenshots/config.png) |
<!-- /pw:screenshots -->

| Grouped by repository, then status | Choosing the view |
| --- | --- |
| ![Grouped by repository, then status](docs/screenshots/grouped.png) | ![Choosing the view](docs/screenshots/view-panel.png) |

<!-- pw:features -->
## Features

- **Panel icon at a glance.** A badge counts what needs you. A dot means
  something changed since you last looked. The tooltip also says how many items
  wait on others. Click to open the list, middle-click to refresh.
- **Every item has one status.** The list is grouped by it by default, in this
  order:
  - **Needs me**: review requested (also re-requested), changes requested on
    your PR, CI failing, merge conflict, ready to merge, a new comment by a
    human, newly assigned.
  - **Changed**: something moved since you last looked, for example
    "CI: running → passing", "Approved", "Merged". Your own comments and
    reviews (and the approval or request removal they cause) never count.
  - **Waiting on others**: awaiting review, checks running, awaiting the
    author, open issues.

  Each row starts with the item's number, in bold, and shows why it is there,
  using reason chips and a change summary.
- **Tracks your account's open items**: PRs you authored, review requests
  (team requests optional), PRs you reviewed, issues you opened, and items
  assigned to you.
- **Notifications and sound.** By default you get a KDE notification when an
  item starts needing you. Changed and waiting items can notify too. At most
  one sound plays per check, chosen by priority, and each class has its own
  sound: pick any installed system sound (your KDE sound theme, Ocean and
  freedesktop are listed) and preview it, or choose a custom file. Do Not
  Disturb silences the sound. If your system mutes notification sounds, the
  *Notifications* settings page says so and where to unmute them. When it cannot
  tell (it reads PipeWire's saved state), it shows nothing.
  There is no burst of notifications on first run, and you get one "While you
  were away" summary after a suspend or an offline gap.
- **Filters and search.** Scope settings decide what is tracked at all:
  team requests, drafts, assigned items, excluded repos or orgs, and bots
  whose comments count as human. The filter menu narrows the list by type,
  relation, status, reason or repository, and a banner always says how many
  items it hides. A search box matches title, `owner/repo#number` or author.
- **Favorites.** Mark a repository as favorite from the menu of any of its items,
  or in the *Favorites* settings page. The star button switches the list between
  your favorites and everything, and is remembered. It adds up with the filters
  and the search, and *Show all* on the banner undoes both. Only the list
  changes: the icon, notifications and sounds still cover everything.
- **Grouping and sorting.** The View button groups the list by up to three
  levels, such as repository, then status, or by none for a plain list. You can
  group by status, repository, organization, reason, relation or type.
  - *Order of the groups*: repositories and organizations with an item that needs
    you come first, then the rest, each part A–Z. The other groupings have a fixed
    order, most pressing first for status and reason.
  - *One place per item*: an item with several reasons or relations is listed once,
    under its main one.
  - *No repetition*: a row leaves out what its group headers already say, such as
    the repository, the organization or the main reason. Its tooltip still shows
    everything.
  - *Collapsing*: click a header to hide its group; the header keeps its count.
    Each grouping remembers its own collapsed groups.
  - *Sorting* applies inside the innermost group: by priority (the default), most
    recent activity, waiting longest, repository A–Z, or newest created.

  All of it is remembered.
- **Item actions**: open in the browser (marks it seen), mark seen, mark all
  seen, mark as unseen (the item shows as changed again until you see it,
  without a notification), snooze (1 h, 4 h, tomorrow 09:00, or until it changes), mute (unmute
  from the *Muted* settings page), copy the URL, and copy
  `gh pr checkout <n> -R owner/repo`.
- **Light on the API rate limit.** Every 60 s it asks GitHub's notifications
  endpoint whether anything happened, which costs nothing when nothing did.
  One GraphQL search for the ids, then the details in small parallel batches
  (about 21 points for 190 items) refreshes everything every 3 minutes, or
  sooner when there is activity on an item it tracks (or a new review request
  or assignment), but never more often than once a minute. Mentions and
  watched threads elsewhere never trigger it. At
  the defaults that is about 420 of your 5 000 points per hour (≈ 8%). It backs
  off when the budget runs low or GitHub asks it to slow down.
- **Read-only and private.** It never writes to GitHub. It talks to GitHub only
  through your `gh` CLI. It stores no token, and item state stays in
  `~/.local/state/reviewradar/`.

**One widget per account is the normal setup.** Each instance polls and
notifies on its own, so two instances for the same account double the API
cost and both notify. Add a second instance only for another host, such as a
GitHub Enterprise server.
<!-- /pw:features -->

## Requirements

| | Plasma 6 | Plasma 5 |
| --- | --- | --- |
| Plasma | 6.x | 5.27 |
| Frameworks, Qt | KF6, Qt 6 | KF5 5.103 or newer (as in Debian 12), Qt 5.15 |
| Release file | `…-plasma6.plasmoid` | `…-plasma5.plasmoid` |
| Backend | `python3` 3.7 or newer (standard library) and `gh` | the same |
| Sounds (optional) | libcanberra's `canberra-gtk-play` | the same |
| Muted sounds message (optional) | PipeWire's `pw-metadata` | the same |
| Sound file dialog | included in Qt 6 | `qml-module-qt-labs-platform` (Debian name; only a recommended package of Plasma there). Without it, the custom sound dialog still works but cannot preselect the current file |

The Plasma 5 package is tested on Debian 12 (Python 3.11). Kubuntu 24.04 and
openSUSE Leap 15.6 also ship Plasma 5.27 but are not tested. The default
`python3` on Leap 15.6 is 3.6, which is too old for the backend, so `python3`
there must be a newer version.

<!-- pw:requirements -->
- [GitHub CLI](https://cli.github.com/) (`gh`) 2.40 or newer, logged in:
  `gh auth login` (check with `gh auth status`). The widget uses its active
  account for the configured host.
- Python 3 (standard library only).
- `qdbus6` (Qt 6 tools), or Qt 5's `qdbus` (`qdbus-qt5` on Fedora and
  openSUSE) on Plasma 5, used to read the Do Not Disturb state.
- Optional: libcanberra's `canberra-gtk-play` for sounds. Without it, sound
  is off and the settings page says why.
- Optional: PipeWire's `pw-metadata`, which lets the settings page tell you when
  the system mutes notification sounds. Without it, nothing is shown.
<!-- /pw:requirements -->

## Installation

### Which file do I download?

Releases after v0.1.0 have two files. Check your Plasma version with
`plasmashell --version`:

- Plasma 6 → `com.jilles.reviewradar-X.Y.Z-plasma6.plasmoid`
- Plasma 5.27 → `com.jilles.reviewradar-X.Y.Z-plasma5.plasmoid`

v0.1.0 came out before the split: its only file,
`com.jilles.reviewradar-0.1.0.plasmoid`, is the Plasma 6 package.

Both packages have the same plugin id and version, and they share settings and
item state. If you upgrade your desktop from Plasma 5 to Plasma 6, install the
`-plasma6` file and everything carries over.

### Plasma 6

1. Download the latest `-plasma6.plasmoid` file from [Releases](https://github.com/jillesmc/plasma-reviewradar/releases).
2. Install it:
   ```sh
   kpackagetool6 -t Plasma/Applet -i com.jilles.reviewradar-*-plasma6.plasmoid
   ```
   Or use *Add Widgets… → Get New → Install Widget From Local File…*.
3. Right-click your panel or desktop → *Add Widgets…* → search for **Review Radar**.

From source:

```sh
git clone https://github.com/jillesmc/plasma-reviewradar.git
kpackagetool6 -t Plasma/Applet -i plasma-reviewradar
```

To upgrade, use `kpackagetool6 -t Plasma/Applet -u <path>`. Then run
`systemctl --user restart plasma-plasmashell` so running instances reload.

### Plasma 5.27

1. Download the latest `-plasma5.plasmoid` file from [Releases](https://github.com/jillesmc/plasma-reviewradar/releases).
2. Install it:
   ```sh
   kpackagetool5 -t Plasma/Applet -i com.jilles.reviewradar-*-plasma5.plasmoid
   ```
3. Right-click your panel or desktop → *Add Widgets…* → search for **Review Radar**.

To upgrade, use `kpackagetool5 -t Plasma/Applet -u <file>`, then restart
plasmashell as above. From source, build the package first
(`python3 tools/plasma5.py build`) and install `build/plasma5`.

![Review Radar on Plasma 5.27](docs/screenshots/plasma5-full.png)

The Plasma 5 package has the same features as the Plasma 6 one; there are no
known gaps.

## Development

The widget is plain QML. The backend (`contents/code/radar.py` and the
`contents/code/radar/` package) uses only the Python standard library, so
there is nothing to compile.

```sh
plasmoidviewer -a .          # preview (from plasma-sdk)
journalctl --user -f -t plasmashell
```

Run the tests (they need Python 3.9 or newer):

```sh
python3 -m unittest discover -s tests          # backend (unit + CLI integration)
/usr/lib/qt6/bin/qmltestrunner -input tests/qml  # QML helpers (Qt Quick Test)
```

Preview with recorded fixtures instead of your real account. `tests/fake_gh.py`
stands in for `gh`, and a temporary state directory keeps your real state
untouched:

```sh
RADAR_GH=$PWD/tests/fake_gh.py RADAR_FAKE_SCENARIO=scenario_mixed \
RADAR_STATE_DIR=$(mktemp -d) plasmoidviewer -a .
```

Other scenarios (`scenario_long_text`, `scenario_120_needs`, `offline`,
`unauth`, `rate_exhausted`, …) are listed at the top of `tests/fake_gh.py`.
The backend is also a CLI that prints JSON, for example
`python3 contents/code/radar.py poll --dry-run` shows what the widget would
display.

### Plasma 5 package

The Plasma 6 code in `contents/` is the source of truth. `tools/plasma5.py`
builds the Plasma 5 package in `build/plasma5/`: it copies `contents/`, adds
versions to the QML imports, generates Plasma 5 metadata and swaps in the
Plasma 5 variants from `plasma5/contents/` for the few files whose API differs.

After you change a file listed in `plasma5/overlay.json`, update its variant in
`plasma5/` and record the review:

```sh
python3 tools/plasma5.py rebase contents/ui/main.qml
```

Until then `python3 tools/plasma5.py check` (and CI) fails with a hint. Files
without a variant need no extra work.

Run the Plasma 5 checks locally in a Debian 12 container (Python suites,
package build, QML tests on Qt 5.15, `qmllint`, a `plasmoidviewer` load test
with fixtures and a settings page smoke test). The log and a screenshot go to
`build/plasma5-check/`:

```sh
docker build -t reviewradar-plasma5 docker/plasma5
docker run --rm -v "$PWD":/src -w /src reviewradar-plasma5 docker/plasma5/run-checks.sh
```

### CI

CI runs the full suites once per code state. `tools/ci_plan.py` skips them on
`main` when an identical tree already passed, and runs only quick checks when
nothing but release files or documentation changed. The job summary shows the
decision and links the run it relies on. To run everything, start the workflow
by hand.

### Releases

Commits follow [Conventional Commits](https://www.conventionalcommits.org/).
[release-please](https://github.com/googleapis/release-please) opens a release
PR. Merging it tags the version, updates `CHANGELOG.md` and `metadata.json`,
and attaches both `.plasmoid` files to the GitHub Release.
`tools/package-release.sh X.Y.Z` builds and checks them, and you can run it
locally as a dry run (output in `build/release/`).

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).
