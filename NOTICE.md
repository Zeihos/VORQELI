# Third-party attributions and build manifest

**VORQELI Connect is NOT an official Flowseal / GeoHide application.**

* `Flowseal/zapret-discord-youtube` — MIT licensed. VORQELI supports two
  official stable releases and downloads only the exact release ZIP whose
  SHA-256 matches GitHub's published release `digest`:

  * `1.10.4` — https://github.com/Flowseal/zapret-discord-youtube/releases/tag/1.10.4
    pinned archive SHA-256:
    `291af673bd0238506f9548e0e94ca0abf244000f4c9a06960544fb01c5f97b34`.
    Profiles: `ALT1`–`ALT13` plus 9 extra profiles (`winws.exe`).
  * `2.0.0` — https://github.com/Flowseal/zapret-discord-youtube/releases/tag/2.0.0
    pinned archive SHA-256:
    `d684dd566ff286a4c4fc5615e06455058859f01e98142e2853468a9509ac3d70`.
    Profiles: `ALT1`–`ALT14` plus 10 extra profiles (`winws2.exe`, Lua).

  Neither official ZIP contains `LICENSE.txt`, so VORQELI includes the
  byte-identical Flowseal license from the pinned tag in
  `assets/Flowseal-zapret-1.10.3-LICENSE.txt` and copies it beside the
  verified binaries. Archives are unpacked as data only: VORQELI never
  executes `.bat` or `service.bat`. Underlying components may include
  WinDivert and other third-party licenses; refer to upstream binary bundle
  notices.

* `Flowseal/tg-ws-proxy` — MIT licensed, pinned commit
  `9f71904e1a4a282fd9e5044bbb71d59f4d30576b` (release v1.11.4):
  https://github.com/Flowseal/tg-ws-proxy
  Licensing details: https://github.com/Flowseal/tg-ws-proxy/blob/main/LICENSE
  This software is included during the Windows build. Copyright (c) 2026
  Flowseal.

* **GeoHide** — operated by an independent third party:
  https://geohide.ru/ . GeoHide is NOT included as software and is NOT an
  engine of VORQELI. Only on an explicit user action VORQELI can perform a
  reversible cleanup of legacy GeoHide HOSTS/DNS entries left by earlier
  versions; connecting never edits HOSTS and never changes system DNS or
  network adapters.

* `Pillow` — Python Imaging Library fork, HPND license.
* `pystray` — tray integration, LGPLv3 or compatible terms depending on
  bundled version.
* `PyInstaller` — used only to build the executable; see its license and
  exception.

All third-party components retain their own copyright and license
obligations. For public redistribution of packaged applications, verify and
include the exact license notices from the selected dependency versions and
their transitive packages.
