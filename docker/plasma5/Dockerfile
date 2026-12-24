# Plasma 5.27 validation image (Debian 12: Plasma 5.27, KF 5.103, Qt 5.15, Python 3.11).
#   docker build -t reviewradar-plasma5 docker/plasma5
#   docker run --rm -v "$PWD":/src -w /src reviewradar-plasma5 docker/plasma5/run-checks.sh
# Package -> QML module (checked with apt-file on Debian 12):
#   plasma-framework                          org.kde.plasma.{core,components 3,extras,plasmoid}, Kirigami bits
#   plasma-workspace                          org.kde.plasma.workspace.components
#   qml-module-org-kde-kirigami2              org.kde.kirigami 2.x
#   qml-module-org-kde-kcm                    org.kde.kcm (KF6 org.kde.kcmutils)
#   qml-module-org-kde-notifications          org.kde.notification
#   qml-module-org-kde-kquickcontrolsaddons   org.kde.kquickcontrolsaddons
#   qml-module-org-kde-qqc2desktopstyle       default QQC2 style used by Plasma 5 apps/plasmoidviewer
#   gnome-session-canberra                    /usr/bin/canberra-gtk-play (libcanberra sound player)
#   imagemagick                               `import -window root` screenshot of the Xvfb display
#   dbus                                      dbus-run-session for plasmoidviewer
#   plasma-desktop                            org.kde.desktopcontainment, plasmoidviewer's default
#                                             containment (plasma-desktop-data alone lacks its plugins)
#   qml-module-org-kde-kitemmodels            org.kde.kitemmodels, needed by plasmoidviewer's own
#                                             settings dialog (not by the config smoke test)
#   qml-module-qt-labs-platform               Qt.labs.platform 1.1 FileDialog (custom sound file)
#   qdbus-qt5                                 qdbus, the backend's Do Not Disturb reader on Plasma 5
FROM debian:12

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      plasma-sdk \
      plasma-workspace \
      plasma-framework \
      qml-module-org-kde-kirigami2 \
      qml-module-org-kde-kcm \
      qml-module-org-kde-notifications \
      qml-module-org-kde-kquickcontrolsaddons \
      qml-module-org-kde-qqc2desktopstyle \
      qml-module-qtquick2 \
      qml-module-qtquick-window2 \
      qml-module-qtquick-layouts \
      qml-module-qtquick-controls2 \
      qml-module-qtquick-dialogs \
      qml-module-qtquick-shapes \
      qml-module-qtqml-models2 \
      qml-module-qttest \
      qtdeclarative5-dev-tools \
      xvfb \
      xauth \
      imagemagick \
      dbus \
      dbus-x11 \
      python3 \
      gnome-session-canberra \
      ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Separate layer: plasmoidviewer shows no applet without its default containment.
RUN apt-get update \
 && apt-get install -y --no-install-recommends plasma-desktop \
 && rm -rf /var/lib/apt/lists/*

# Separate layer: packages added after the base image (settings dialog, file
# dialog, qdbus for Do Not Disturb).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      qml-module-org-kde-kitemmodels \
      qml-module-qt-labs-platform \
      qdbus-qt5 \
 && rm -rf /var/lib/apt/lists/*

# Qt5 tools live outside PATH on Debian (qtchooser wrappers need QT_SELECT).
ENV PATH=/usr/lib/qt5/bin:$PATH \
    QT_SELECT=qt5

WORKDIR /src
