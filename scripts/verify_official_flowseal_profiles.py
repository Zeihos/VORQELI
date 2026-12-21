"""Read-only WinWS argument compatibility smoke for official Flowseal ZIPs.

Executed on isolated Windows CI. Downloads only SHA-256-pinned official releases
into a temporary directory; never launches winws.exe/winws2.exe, installs
drivers, executes .bat files or edits HOSTS.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from vorqeli_connect.assets_manager import (
    KNOWN_RELEASES, ZAPRET_SHA256, ZAPRET_TAG, ensure_zapret, engine_integrity,
)
from vorqeli_connect.flowseal_alts import (
    ALL_ALT_MODES, ALT_MODES, ALT_PRIORITY, ALT_PRIORITY_V2, EXTRA_PROFILE_FILES,
    EXTRA_PROFILE_FILES_V2, build_alt_arguments, detect_bundle_kind,
)


def _check(root: Path, kind: str, modes, priority, extra) -> int:
    assert root.name == 'zapret-' + kind
    assert detect_bundle_kind(root) == kind
    assert engine_integrity(root, release_sha=KNOWN_RELEASES[kind][1]) == 'verified'
    assert set(priority) == set(modes)
    profiles = (*modes, *extra)
    for mode in profiles:
        args = build_alt_arguments(root, mode)
        assert args, mode
        assert '--wf-tcp' in ''.join(args), mode
        assert not any('.bat' in item.lower() for item in args), mode
        assert not any('%' in item for item in args), mode
        # Every profile must still work when Game Filter is enabled.
        game_args = build_alt_arguments(root, mode, game_mode='all',
                                        game_tcp_ports='1024-65535',
                                        game_udp_ports='1024-65535')
        assert game_args, mode
    return len(profiles)


def main() -> None:
    assert ZAPRET_TAG == '1.10.4', 'Review compatibility after changing the pinned release'
    assert ZAPRET_SHA256 == '291af673bd0238506f9548e0e94ca0abf244000f4c9a06960544fb01c5f97b34'
    assert set(ALT_PRIORITY) == set(ALT_MODES)
    with TemporaryDirectory(prefix='vorqeli-official-flowseal-') as temporary:
        base = Path(temporary)
        root = ensure_zapret(base_dir=base)
        count = _check(root, ZAPRET_TAG, ALT_MODES, ALT_PRIORITY, EXTRA_PROFILE_FILES)
        assert count == 22
        assert (root / 'bin' / 'winws.exe').is_file()
        print('Official Flowseal ' + ZAPRET_TAG + ': ' + str(count) + '/22 profiles parsed safely')
        root2 = ensure_zapret(base_dir=base, version='2.0.0')
        count2 = _check(root2, '2.0.0', ALL_ALT_MODES, ALT_PRIORITY_V2, EXTRA_PROFILE_FILES_V2)
        assert count2 == 24
        assert (root2 / 'bin' / 'winws2.exe').is_file()
        print('Official Flowseal 2.0.0: ' + str(count2) + '/24 profiles parsed safely')


if __name__ == '__main__':
    main()
