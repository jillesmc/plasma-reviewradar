import QtQuick
import org.kde.plasma.configuration

ConfigModel {
    ConfigCategory {
        name: i18n("General")
        icon: "configure"
        source: "configGeneral.qml"
    }
    ConfigCategory {
        name: i18n("Scope")
        icon: "view-filter"
        source: "configScope.qml"
    }
    ConfigCategory {
        name: i18n("Favorites")
        icon: "starred-symbolic"
        source: "configFavorites.qml"
    }
    ConfigCategory {
        name: i18n("Notifications")
        icon: "preferences-desktop-notification-bell"
        source: "configNotifications.qml"
    }
    ConfigCategory {
        name: i18n("Muted")
        icon: "notifications-disabled"
        source: "configMuted.qml"
    }
}
