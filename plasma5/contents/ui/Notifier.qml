import QtQuick
import org.kde.notification

import "labels.js" as Labels

// KDE popups (_uiux S10, ADR-004): componentName plasma_workspace, eventId
// notification (Action=Popup only, so the popup itself is silent; sounds come
// from SoundPlayer). Titles and bodies come from labels.js.
//
// Every Notification stays referenced in `live` until it closes: an
// unreferenced one can be garbage-collected and its actions would never fire
// (spec Known Risks). autoDelete is off so the C++ side never deletes an
// object QML still holds; `closed` releases it.
//
// Plasma 5.27 variant (plasma5/overlay.json): KF5 Notification has no
// NotificationAction; actions are a string list (action N fires
// actionNActivated) and defaultAction is a label that fires defaultActivated.
Item {
    id: notifier

    // Popups kept alive at once; the oldest is closed beyond this (a safety cap).
    property int maxLive: 20
    property var live: []

    signal openRequested(var item)
    signal expandRequested()

    function track(notification) {
        live.push(notification);
        while (live.length > maxLive)
            live.shift().close();
        notification.sendEvent();
    }

    function release(notification) {
        const at = live.indexOf(notification);
        if (at >= 0)
            live.splice(at, 1);
        notification.destroy();
    }

    // One popup per item: title by reason (or change), body "owner/repo#n · title".
    function notifyItem(item, popup) {
        track(itemPopup.createObject(notifier, {
            item: item,
            title: Labels.popupTitle(popup),
            text: Labels.popupBody(item)
        }));
    }

    // Coalesced or catch-up summary: "5 items need you" / "While you were away".
    function notifySummary(summary) {
        track(summaryPopup.createObject(notifier, {
            title: Labels.summaryTitle(summary),
            text: Labels.summaryBody(summary)
        }));
    }

    Component {
        id: itemPopup

        Notification {
            id: itemNotification

            property var item: null

            componentName: "plasma_workspace"
            eventId: "notification"
            iconName: "vcs-merge"
            urgency: Notification.NormalUrgency
            autoDelete: false
            defaultAction: i18n("Open")
            actions: [i18n("Open")]
            onDefaultActivated: notifier.openRequested(itemNotification.item)
            onAction1Activated: notifier.openRequested(itemNotification.item)
            onClosed: notifier.release(itemNotification)
        }
    }

    Component {
        id: summaryPopup

        Notification {
            id: summaryNotification

            componentName: "plasma_workspace"
            eventId: "notification"
            iconName: "vcs-merge"
            urgency: Notification.NormalUrgency
            autoDelete: false
            defaultAction: i18n("Show")
            actions: [i18n("Show")]
            onDefaultActivated: notifier.expandRequested()
            onAction1Activated: notifier.expandRequested()
            onClosed: notifier.release(summaryNotification)
        }
    }
}
