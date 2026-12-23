# Review Radar

Tracks your GitHub pull requests, review requests and issues, and tells you what needs you

A KDE Plasma 6 widget. It follows your system theme, colors, fonts, icons and locale.

<!-- pw:screenshots -->
<!-- /pw:screenshots -->

<!-- pw:features -->
## Features

- TODO: describe what the widget shows and does.
<!-- /pw:features -->

## Requirements

- KDE Plasma 6
<!-- pw:requirements -->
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

The widget is plain QML. The optional backend scripts in `contents/code` use
only the Python standard library, so there is nothing to compile.

```sh
plasmoidviewer -a .          # preview (from plasma-sdk)
journalctl --user -f -t plasmashell
```

Commits follow [Conventional Commits](https://www.conventionalcommits.org/).
[release-please](https://github.com/googleapis/release-please) opens a release
PR. Merging it tags the version, updates `CHANGELOG.md` and `metadata.json`,
and attaches the `.plasmoid` to the GitHub Release.

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).
