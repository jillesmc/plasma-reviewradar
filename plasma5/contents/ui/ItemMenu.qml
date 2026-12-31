import QtQuick
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components 2.0 as PlasmaComponents2

import "labels.js" as Labels
import "command.js" as Command
import "filters.js" as Filters

// Row menu (_uiux S6): Open, Mark seen (changed rows) or Mark as unseen (seen
// rows), Snooze, Copy link, Copy checkout command (PRs only, absent otherwise),
// Add to or Remove from favorites, Mute. One instance serves every row;
// popupFor() binds it to the row it opens for.
//
// PlasmaExtras.Menu (a QMenu) accepts only flat MenuItems, so the "Snooze ▸"
// submenu is a titled "Snooze" section holding its four choices.
//
// Plasma 5.27 variant (plasma5/overlay.json): the same QMenu-backed Menu and
// MenuItem are PlasmaComponents 2.0 types on KF5 (PlasmaExtras on KF6), and the
// placement enum lives in PlasmaCore.Types.
PlasmaComponents2.Menu {
    id: menu

    property string host: "github.com"
    property var item: null
    property bool canMarkSeen: false
    property var favorites: []
    readonly property string repo: item ? String(item.repo || "") : ""
    readonly property bool isFavorite: Filters.isFavorite(repo, favorites)
    readonly property string checkout: item ? (Command.checkoutCommand(item, host) || "") : ""

    signal openRequested(var item)
    signal markSeenRequested(string itemId)
    signal markUnseenRequested(string itemId)
    signal snoozeRequested(string itemId, string kind)
    signal muteRequested(string itemId)
    signal favoriteToggled(string repo)
    signal copyRequested(string text, string kind)

    // Open for `target` (an item object). With x/y NaN the menu opens below
    // `anchor` (More button, Menu key); else at that point of `anchor` (right-click).
    function popupFor(target, markable, anchor, x, y) {
        item = target;
        canMarkSeen = markable;
        visualParent = anchor;
        if (isNaN(x) || isNaN(y))
            openRelative();
        else
            open(x, y);
    }

    placement: PlasmaCore.Types.BottomPosedLeftAlignedPopup

    PlasmaComponents2.MenuItem {
        text: i18n("Open")
        icon: "document-open"
        onClicked: menu.openRequested(menu.item)
    }
    PlasmaComponents2.MenuItem {
        text: Labels.seenToggleText(menu.canMarkSeen)
        icon: menu.canMarkSeen ? "checkmark" : "mail-mark-unread"
        onClicked: {
            if (menu.canMarkSeen)
                menu.markSeenRequested(menu.item.id);
            else
                menu.markUnseenRequested(menu.item.id);
        }
    }
    PlasmaComponents2.MenuItem {
        section: true
        text: i18n("Snooze")
    }
    PlasmaComponents2.MenuItem {
        text: Labels.snoozeText("1h")
        icon: "chronometer"
        onClicked: menu.snoozeRequested(menu.item.id, "1h")
    }
    PlasmaComponents2.MenuItem {
        text: Labels.snoozeText("4h")
        icon: "chronometer"
        onClicked: menu.snoozeRequested(menu.item.id, "4h")
    }
    PlasmaComponents2.MenuItem {
        text: Labels.snoozeText("tomorrow")
        icon: "chronometer"
        onClicked: menu.snoozeRequested(menu.item.id, "tomorrow")
    }
    PlasmaComponents2.MenuItem {
        text: Labels.snoozeText("change")
        icon: "chronometer"
        onClicked: menu.snoozeRequested(menu.item.id, "change")
    }
    PlasmaComponents2.MenuItem {
        separator: true
    }
    PlasmaComponents2.MenuItem {
        text: i18n("Copy link")
        icon: "edit-copy"
        onClicked: menu.copyRequested(menu.item.url, "link")
    }
    PlasmaComponents2.MenuItem {
        text: i18n("Copy checkout command")
        icon: "vcs-branch"
        visible: menu.checkout !== ""
        onClicked: menu.copyRequested(menu.checkout, "checkout")
    }
    PlasmaComponents2.MenuItem {
        separator: true
    }
    PlasmaComponents2.MenuItem {
        text: Labels.favoriteToggleText(menu.repo, menu.isFavorite)
        icon: menu.isFavorite ? "non-starred-symbolic" : "starred-symbolic"
        onClicked: menu.favoriteToggled(menu.repo)
    }
    PlasmaComponents2.MenuItem {
        text: i18n("Mute")
        icon: "notifications-disabled"
        onClicked: menu.muteRequested(menu.item.id)
    }
}
