# Review Radar

Tracks your GitHub pull requests, review requests and issues, and tells you what needs you

A KDE Plasma 6 widget. It follows your system theme, colors, fonts, icons and locale.

<!-- pw:screenshots -->
| Light theme | Dark theme |
| --- | --- |
| ![Light theme](docs/screenshots/full-light.png) | ![Dark theme](docs/screenshots/full-dark.png) |

| In a panel | Settings |
| --- | --- |
| ![In a panel](docs/screenshots/panel.png) | ![Settings](docs/screenshots/config.png) |
<!-- /pw:screenshots -->

<!-- pw:features -->
## Features

- **Panel icon at a glance.** A badge counts what needs you. A dot means
  something changed since you last looked, and a ring means something is
  waiting on others. Click to open the list, middle-click to refresh.
- **Three sections, in a fixed order:**
  - **Needs me**: review requested (also re-requested), changes requested on
    your PR, CI failing, merge conflict, ready to merge, a new comment by a
    human, newly assigned.
  - **Changed**: something moved since you last looked, for example
    "CI: running → passing", "Approved", "Merged". Your own comments and
    reviews (and the approval or request removal they cause) never count.
  - **Waiting on others**: awaiting review, checks running, awaiting the
    author, open issues.

  Each row shows why it is there, using reason chips and a change summary.
- **Tracks your account's open items**: PRs you authored, review requests
  (team requests optional), PRs you reviewed, issues you opened, and items
  assigned to you.
- **Notifications and sound.** By default you get a KDE notification when an
  item starts needing you. Changed and waiting items can notify too. At most
  one sound plays per check, chosen by priority, and each class has its own
  sound: pick any installed system sound (your KDE sound theme, Ocean and
  freedesktop are listed) and preview it, or choose a custom file. Do Not
  Disturb silences the sound.
  There is no burst of notifications on first run, and you get one "While you
  were away" summary after a suspend or an offline gap.
- **Filters and search.** Scope settings decide what is tracked at all:
  team requests, drafts, assigned items, excluded repos or orgs, and bots
  whose comments count as human. The filter menu narrows the list by type,
  relation, status, reason or repository, and a banner always says how many
  items it hides. A search box matches title, `owner/repo#number` or author.
- **Sorting.** The sort menu orders the rows inside each section (the
  sections stay fixed): by priority (the default), most recent activity,
  waiting longest, repository A–Z, or newest created. It is remembered.
- **Item actions**: open in the browser (marks it seen), mark seen, mark all
  seen, mark as unseen (the item shows as changed again until you see it,
  without a notification), snooze (1 h, 4 h, tomorrow 09:00, or until it changes), mute (unmute
  from the *Muted* settings page), copy the URL, and copy
  `gh pr checkout <n> -R owner/repo`.
- **Light on the API rate limit.** Every 60 s it asks GitHub's notifications
  endpoint whether anything happened, which costs nothing when nothing did.
  One GraphQL query (about 21 points) refreshes everything every 3 minutes, or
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

- KDE Plasma 6
<!-- pw:requirements -->
- [GitHub CLI](https://cli.github.com/) (`gh`) 2.40 or newer, logged in:
  `gh auth login` (check with `gh auth status`). The widget uses its active
  account for the configured host.
- Python 3 (standard library only).
- `qdbus6` (Qt 6 tools), used to read the Do Not Disturb state.
- Optional: libcanberra's `canberra-gtk-play` for sounds. Without it, sound
  is off and the settings page says why.
<!-- /pw:requirements -->

## Installation

From a release:

1. Download the latest `.plasmoid` file from [Releases](https://github.com/jillesmc/plasma-reviewradar/releases).
2. Install it:
   ```sh
   kpackagetool6 -t Plasma/Applet -i com.jilles.reviewradar-*.plasmoid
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

## Development

The widget is plain QML. The backend (`contents/code/radar.py` and the
`contents/code/radar/` package) uses only the Python standard library, so
there is nothing to compile.

```sh
plasmoidviewer -a .          # preview (from plasma-sdk)
journalctl --user -f -t plasmashell
```

Run the tests:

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

Commits follow [Conventional Commits](https://www.conventionalcommits.org/).
[release-please](https://github.com/googleapis/release-please) opens a release
PR. Merging it tags the version, updates `CHANGELOG.md` and `metadata.json`,
and attaches the `.plasmoid` to the GitHub Release.

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).
