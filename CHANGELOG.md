# Changelog

## [0.6.0](https://github.com/jillesmc/plasma-reviewradar/compare/v0.5.0...v0.6.0) (2026-12-31)


### Features

* draw a larger needs-me count in a new panel icon ([0362731](https://github.com/jillesmc/plasma-reviewradar/commit/03627318af24eac93c9bf68b44b2e8b1745e1be7))


### Bug Fixes

* keep the changed dot round after the needs-me badge goes away ([ef65cf4](https://github.com/jillesmc/plasma-reviewradar/commit/ef65cf4e298dd0a43604e34fa7329b859adc65ba))

## [0.5.0](https://github.com/jillesmc/plasma-reviewradar/compare/v0.4.0...v0.5.0) (2026-12-31)


### Features

* add a Favorites page to the settings ([1162d99](https://github.com/jillesmc/plasma-reviewradar/commit/1162d99c4df605769a47af22c1f7496b33197bfe))
* show only favorite repositories with a star button ([396b761](https://github.com/jillesmc/plasma-reviewradar/commit/396b761211a547056d44d917758dbbb33cd060ce))
* show the item number first, in bold, before the title ([0c91598](https://github.com/jillesmc/plasma-reviewradar/commit/0c91598fed3560a02dd98aaf0cde3476e84fafc2))

## [0.4.0](https://github.com/jillesmc/plasma-reviewradar/compare/v0.3.0...v0.4.0) (2026-12-30)


### Features

* drop from grouped rows what their headers already say ([d250e0b](https://github.com/jillesmc/plasma-reviewradar/commit/d250e0b780d004585d17a0171aa10b8a846abc4a))


### Bug Fixes

* keep the click that closes the Filters menu from opening the item below it ([2380018](https://github.com/jillesmc/plasma-reviewradar/commit/2380018a15b473137dba0eedcd8b3ca419d43db6))
* keep the click that closes the Filters menu from opening the item below it ([fc3b6d7](https://github.com/jillesmc/plasma-reviewradar/commit/fc3b6d7ee6fcbddad86bc3f1b863ee68dacc4c5f))

## [0.3.0](https://github.com/jillesmc/plasma-reviewradar/compare/v0.2.1...v0.3.0) (2026-12-25)


### Features

* group the popup list and warn about muted notification sounds ([d7af14d](https://github.com/jillesmc/plasma-reviewradar/commit/d7af14d7a3b8ad79e778c5a898c9d408c47d232a))
* group the popup list by up to three levels ([bd0f761](https://github.com/jillesmc/plasma-reviewradar/commit/bd0f761009dd77221b98e3efb24b804f546a67c8))
* warn in the settings when the system mutes notification sounds ([f1f2047](https://github.com/jillesmc/plasma-reviewradar/commit/f1f2047a8fa58937d303a1970ad4679b5d73f2a8))

## [0.2.1](https://github.com/jillesmc/plasma-reviewradar/compare/v0.2.0...v0.2.1) (2026-12-24)


### Bug Fixes

* avoid RESOURCE_LIMITS_EXCEEDED by fetching item fields in small batches ([35bc9fa](https://github.com/jillesmc/plasma-reviewradar/commit/35bc9fa06ffc8e62b32f2630fd87758c8a1cf3be))
* avoid RESOURCE_LIMITS_EXCEEDED by fetching item fields in small batches ([3d6259c](https://github.com/jillesmc/plasma-reviewradar/commit/3d6259cbdb28d9bc5114b24a50c67801c758dffd))
* keep the panel icon visible under the needs-me badge ([374b1c4](https://github.com/jillesmc/plasma-reviewradar/commit/374b1c41c7085f474636845b2cbf6c79da3dcb46))
* keep the panel icon visible under the needs-me badge ([bb3bf88](https://github.com/jillesmc/plasma-reviewradar/commit/bb3bf88bbe14c50ced84921ef392e146047ca383))

## [0.2.0](https://github.com/jillesmc/plasma-reviewradar/compare/v0.1.0...v0.2.0) (2026-12-24)


### Features

* add the Plasma 5.27 variants ([ebceb2c](https://github.com/jillesmc/plasma-reviewradar/commit/ebceb2c9c65fb1a98d4d41ec9409bc07d3f2bf7b))
* add tools/plasma5.py to build the Plasma 5 package ([84eb1d1](https://github.com/jillesmc/plasma-reviewradar/commit/84eb1d10ad8ed5ffc6254e00089a35a9f6f9cbb8))
* ship -plasma6 and -plasma5 packages with each release ([35cf1a1](https://github.com/jillesmc/plasma-reviewradar/commit/35cf1a1b9898b7ba5c520f7d3625acaeae02f289))
* support Plasma 5.27 from the same source ([5df7d81](https://github.com/jillesmc/plasma-reviewradar/commit/5df7d8121efc2660458dd21c6e9518c7bedfa2d7))


### Bug Fixes

* break the Qt 5 binding loops on the popup height and the filter menu TypeError ([b8af9d7](https://github.com/jillesmc/plasma-reviewradar/commit/b8af9d7b37fcc7ecea6ff38d02d1463e241159fc))
* close the sort and filter menus after a choice ([338e992](https://github.com/jillesmc/plasma-reviewradar/commit/338e992b104144de46ba59442514ae52ea57e20e))
* keep labels working after a settings page closes and quiet Qt 5 layout warnings ([70bf32d](https://github.com/jillesmc/plasma-reviewradar/commit/70bf32d23df1407fedff42b2b1bb9950ca2c15fa))
* preselect the Plasma 5 sound file and reject Qt 6 import versions ([0e0d30f](https://github.com/jillesmc/plasma-reviewradar/commit/0e0d30f12e53a232a958be245f7225eb721fb91a))
* read Do Not Disturb on Plasma 5 and keep the release syntax check ([4337bd7](https://github.com/jillesmc/plasma-reviewradar/commit/4337bd749cd0d7df34b035d0927e1d344ffbd07a))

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
