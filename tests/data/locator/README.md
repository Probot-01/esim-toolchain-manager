# Locator test data

| File | Source |
|---|---|
| `flatpak-info.txt` | **Hand-written.** No Flatpak eSim was installed anywhere we could capture from. It follows the `key: value` layout `flatpak info <app>` prints (flatpak 1.14), with the app id from eSim's `flatpak/org.fossee.eSim.yml:11`. The version and location values are made up. |
| `esim-2.5-launcher.sh` | **Hand-written.** An older-style launcher that `cd`s into the tree and runs `Application.py` from there, as eSim installers before 2.6 did. Used with a fake 2.5 tree (`VERSION` = `2.5`). |

The native 2.6 case uses the real `full-24.04` captures (`/usr/bin/esim`,
`~/.esim/config.ini`, `VERSION`, the `src/frontEnd` listing), rebuilt by
`tests/corpus.py`.
