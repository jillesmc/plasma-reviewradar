import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore

import "configpages.js" as ConfigPages
import "filters.js" as Filters

// Favorites page (US-505): the repositories that the star in the popup shows. The field
// suggests the tracked ones, read from `radar.py state` (local, no network); without an
// answer there are no suggestions and typing still works.
//
// Plasma 5.27 variant (plasma5/overlay.json): the executable engine is
// PlasmaCore.DataSource (Plasma5Support does not exist on Plasma 5).
KCM.SimpleKCM {
    id: page

    property var cfg_favoriteRepos: []
    property var cfg_favoriteReposDefault: []

    readonly property var favorites: Filters.normalizeFavorites(cfg_favoriteRepos)
    property var tracked: []

    // Apply stores the whole list, so a favorite added or removed in the popup while
    // this page is open is taken over here at once; edits not applied yet stay.
    readonly property var stored: Plasmoid.configuration.favoriteRepos
    property var lastStored: null

    function followStored() {
        const now = Filters.normalizeFavorites(stored);
        if (lastStored !== null) {
            const merged = Filters.mergeFavorites(favorites, lastStored, now);
            if (merged.join() !== favorites.join())
                cfg_favoriteRepos = merged;
        }
        lastStored = now;
    }

    onStoredChanged: followStored()

    Component.onCompleted: {
        followStored();
        const script = decodeURIComponent(Qt.resolvedUrl("../code/radar.py").toString().replace(/^file:\/\//, ""));
        const host = String(Plasmoid.configuration.ghHost || "").trim() || "github.com";
        executable.connectSource(ConfigPages.stateCommand(script, host, String(Plasmoid.id)));
    }

    PlasmaCore.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName); // one-shot
            page.tracked = ConfigPages.trackedRepos(ConfigPages.parseJson(data));
        }
    }

    Kirigami.FormLayout {
        FavoritesEditor {
            Kirigami.FormData.label: i18n("Favorite repositories:")
            Kirigami.FormData.labelAlignment: Qt.AlignTop
            Layout.fillWidth: true
            values: page.favorites
            tracked: page.tracked
            onEdited: list => page.cfg_favoriteRepos = list
        }

        QQC2.Label {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
            text: i18n("The star in the popup shows only these repositories. The icon, notifications and sounds still cover everything.")
            wrapMode: Text.Wrap
            font: Kirigami.Theme.smallFont
            enabled: false
        }
    }
}
