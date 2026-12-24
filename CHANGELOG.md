# Changelog

## 0.1.0 (2026-12-24)


### Features

* add General and Notifications settings pages with check-sound ([1f4508a](https://github.com/jillesmc/plasma-reviewradar/commit/1f4508ae2031ca4660ff721600e466438d6958ec))
* add KDE popups, sounds, DND, catch-up and error banners ([78571e3](https://github.com/jillesmc/plasma-reviewradar/commit/78571e382e4814d37127ed0660ca26e4eccd1709))
* add scope settings, view filters and search ([ac84ddd](https://github.com/jillesmc/plasma-reviewradar/commit/ac84ddde4a7500c457d99e6c7cf5e682507e5ac4))
* add snooze, mute, copy actions and the Muted settings page ([6092d8f](https://github.com/jillesmc/plasma-reviewradar/commit/6092d8fb3aa04ed3d8152d15d7a5046971266242))
* **backend:** add hybrid poller with ETag notifications and rate-limit modes ([a541944](https://github.com/jillesmc/plasma-reviewradar/commit/a5419448c3317a603a4c400f1f8436364fcb16a6))
* **backend:** add radar.py backend core with classify, diff, state and gh client ([2b967c8](https://github.com/jillesmc/plasma-reviewradar/commit/2b967c8aeed78ded214d9e1a0d40c7ab352e7655))
* mark as unseen, popup sorting, system sound picker and spacing polish ([1d7bf79](https://github.com/jillesmc/plasma-reviewradar/commit/1d7bf7908a34f41ff9fe53efc206705ea7b62774))
* **ui:** add panel indicator and grouped popup over the radar backend ([e00b131](https://github.com/jillesmc/plasma-reviewradar/commit/e00b1314a75a02d600cd14b1337815491d4ef55a))


### Bug Fixes

* address review r1 findings ([eb56238](https://github.com/jillesmc/plasma-reviewradar/commit/eb5623813d902a56e5ac1a8c349fbe5e07ef2038))
* address review r2 findings ([fe5fa47](https://github.com/jillesmc/plasma-reviewradar/commit/fe5fa4795c7b6c845b78d093a45995a348f0be1f))
* ignore my own actions, keep stale nodes out of scope widening, narrow early triggers ([104a5d5](https://github.com/jillesmc/plasma-reviewradar/commit/104a5d5de870dc94ff169a19073725654aab1edc))
* trigger early queries only for entries that can become visible ([275d789](https://github.com/jillesmc/plasma-reviewradar/commit/275d789d77f32528c62309275aac254bed4020e1))
