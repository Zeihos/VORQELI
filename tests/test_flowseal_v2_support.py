"""Offline regression tests for Flowseal 2.0.0 support and WinWS auto-update."""
from __future__ import annotations

import io
import json
import queue
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from vorqeli_connect import assets_manager as am
from vorqeli_connect import flowseal_alts as fa
from vorqeli_connect.config import Settings, _validate_settings_fields
from vorqeli_connect.engine_adapters import build_dpi_spec


def sha(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


BAT_V2 = (
    '@echo off\n'
    'call service.bat load_game_filter\n'
    'call service.bat load_youtube_ws\n'
    'set "LUA=%~dp0lua\\"\n'
    'start "zapret: %~n0" /min "%BIN%winws2.exe" '
    '--wf-tcp-out=80,443,2053,2083,2087,2096,8443,%GameFilterTCP% '
    '--wf-udp-out=443,19294-19344,50000-50100,%GameFilterUDP% %YoutubeWSOptions% ^\n'
    '--lua-init=@"%LUA%blobs.lua" --lua-init=@"%LUA%zapret-lib.lua" '
    '--lua-init=@"%LUA%zapret-antidpi.lua" ^\n'
    '--template=i ^\n'
    '--ipset-exclude="%LISTS%ipset-exclude.txt" --new ^\n'
    '--template=h ^\n'
    '--hostlist-exclude="%LISTS%list-exclude.txt" --import=i --new ^\n'
    '%YoutubeWSProfile% ^\n'
    '--name="Domain Quic" --filter-udp=443 '
    '--hostlist="%LISTS%list-general.txt" --import=h '
    '--payload=quic_initial --lua-desync=fake:blob=quic_google2:repeats=4 ^\n'
    '--new ^\n'
    '--name="GameFilter TCP" --filter-tcp=%GameFilterTCP% '
    '--ipset="%LISTS%ipset-all.txt" --import=i --payload=tls_client_hello '
    '--lua-desync=fake:blob=stun2:tcp_ts=-600000:repeats=6\n'
)


def fixture_v2(root: Path, extra_bat: str = '') -> Path:
    (root / 'bin').mkdir(parents=True)
    (root / 'lists').mkdir()
    (root / 'lua').mkdir()
    for rel in ('bin/winws2.exe', 'bin/WinDivert64.sys',
                'bin/tls_clienthello_www_google_com.bin',
                'lua/blobs.lua', 'lua/zapret-lib.lua', 'lua/zapret-antidpi.lua',
                'lua/wssize-compensate.lua', 'lua/wssize-retry.lua',
                'lists/list-general.txt', 'lists/list-exclude.txt',
                'lists/ipset-all.txt', 'lists/ipset-exclude.txt'):
        (root / rel).write_bytes(b'x')
    (root / 'LICENSE.txt').write_text('MIT')
    (root / 'general (ALT).bat').write_text(BAT_V2, encoding='utf-8')
    (root / 'general (ALT2).bat').write_text(BAT_V2 + extra_bat, encoding='utf-8')
    return root


def test_detect_bundle_kind_prefers_winws2_with_lua(tmp_path):
    root = fixture_v2(tmp_path / 'v2')
    assert fa.detect_bundle_kind(root) == '2.0.0'
    plain = tmp_path / 'v1'
    (plain / 'bin').mkdir(parents=True)
    (plain / 'bin/winws.exe').write_bytes(b'x')
    assert fa.detect_bundle_kind(plain) == '1.10.4'


def test_v2_profile_expands_youtube_ws_gaps_in_process(tmp_path):
    root = fixture_v2(tmp_path / 'v2')
    args = fa.build_alt_arguments(root, 'alt1')
    joined = ' '.join(args)
    assert all('%' not in item for item in args)
    assert build_dpi_spec(root, 'alt1').argv[0].endswith('winws2.exe')
    assert '.bat' not in joined.lower()
    assert 'wssize-retry.lua' in joined and 'wssize-compensate.lua' in joined
    assert '--lua-desync=fake:blob=quic_google2:repeats=4' in joined
    assert '--lua-desync=wssize_compensate' in joined
    assert '--new' in args
    assert (root / 'lua' / 'wssize-retry.lua').is_file()
    assert (root / 'lua' / 'blobs.lua').is_file()
    spec = build_dpi_spec(root, 'alt1')
    assert spec.argv[0].endswith('winws2.exe')
    game = fa.build_alt_arguments(root, 'alt1', game_mode='all',
                                  game_tcp_ports='1024-65535',
                                  game_udp_ports='1024-65535')
    assert '1024-65535' in ' '.join(game)


def test_v2_rejects_unknown_option_and_missing_lua(tmp_path):
    root = fixture_v2(tmp_path / 'v2')
    bad = root / 'general (ALT3).bat'
    bad.write_text(BAT_V2.replace('--lua-desync=fake:blob=quic_google2:repeats=4',
                                  '--evil-flag=1'), encoding='utf-8')
    with pytest.raises(ValueError, match='Неизвестная переменная'):
        fa.build_alt_arguments(root, 'alt3')
    bad.write_text(BAT_V2.replace('%LUA%blobs.lua', '%LUA%missing.lua'),
                   encoding='utf-8')
    with pytest.raises(ValueError, match='не найден ресурс'):
        fa.build_alt_arguments(root, 'alt3')


def test_v2_tables_and_cross_version_rejections(tmp_path):
    root = fixture_v2(tmp_path / 'v2')
    assert len(fa.ALT_MODES) == 13
    assert len(fa.ALL_ALT_MODES) == 14 and 'alt14' in fa.ALL_ALT_MODES
    assert len(fa.EXTRA_PROFILE_FILES) == 9
    assert len(fa.EXTRA_PROFILE_FILES_V2) == 10
    assert set(fa.ALT_PRIORITY_V2) == set(fa.ALL_ALT_MODES)
    with pytest.raises(ValueError, match='Неизвестный'):
        fa.build_alt_arguments(root, 'fake')
    v1 = tmp_path / 'v1'
    (v1 / 'bin').mkdir(parents=True)
    (v1 / 'lists').mkdir()
    (v1 / 'bin/winws.exe').write_bytes(b'x')
    (v1 / 'lists/list-general.txt').write_text('example.org')
    (v1 / 'LICENSE.txt').write_text('MIT')
    # 'fake'/'multisplit' are direct strategies (not ALT profiles) handled by
    # the adapter; alt14 is a 2.0.0-only official profile.
    with pytest.raises(ValueError, match='1\\.10\\.4'):
        build_dpi_spec(root, 'fake')
    with pytest.raises(ValueError, match='1\\.10\\.4'):
        build_dpi_spec(root, 'multisplit')
    assert build_dpi_spec(v1, 'fake').argv[0].endswith('winws.exe')
    with pytest.raises(ValueError, match='Неизвестный'):
        fa.build_alt_arguments(v1, 'alt14')


def _release(tag, *, draft=False, prerelease=False, digest=None, name=None, url=None):
    asset_name = name or ('zapret-discord-youtube-' + tag + '.zip')
    asset = {
        'name': asset_name,
        'browser_download_url': url or (
            'https://github.com/Flowseal/zapret-discord-youtube/releases/download/'
            + tag + '/' + asset_name),
        'digest': digest,
        'size': 1024,
    }
    return {'tag_name': tag, 'draft': draft, 'prerelease': prerelease, 'assets': [asset]}


def test_parse_releases_filters_and_requires_digest():
    good = 'a' * 64
    payload = [
        _release('3.0.0', digest='sha256:' + good),
        _release('3.1.0-rc1', prerelease=True, digest='sha256:' + 'b' * 64),
        _release('3.2.0', prerelease=True, digest='sha256:' + 'b' * 64),
        _release('3.3.0', draft=True, digest='sha256:' + 'b' * 64),
        _release('3.4.0'),  # no digest
        _release('3.5.0', digest='sha256:zz'),
        _release('3.6.0', digest='sha256:' + 'c' * 64, url='https://evil.example/x.zip'),
        _release('v3.7.0', digest='sha256:' + 'd' * 64),
        _release('2.0.0', digest='sha256:' + 'e' * 64),
    ]
    parsed = am.parse_releases(payload)
    assert parsed == {
        '3.0.0': (
            'https://github.com/Flowseal/zapret-discord-youtube/releases/download/3.0.0/'
            'zapret-discord-youtube-3.0.0.zip', good),
        '2.0.0': (
            'https://github.com/Flowseal/zapret-discord-youtube/releases/download/2.0.0/'
            'zapret-discord-youtube-2.0.0.zip', 'e' * 64),
    }


def test_fetch_releases_uses_injected_reader():
    seen = {}

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_open(request, timeout=0):
        seen['url'] = request.full_url
        return Response(json.dumps([_release('2.0.0', digest='sha256:' + 'f' * 64)]).encode())

    parsed = am.fetch_releases(open_url=fake_open)
    assert seen['url'] == am.ZAPRET_RELEASES_API
    assert parsed['2.0.0'][1] == 'f' * 64


def test_ensure_zapret_v2_manifest_resources_and_cache(tmp_path, monkeypatch):
    engine = tmp_path / 'general (ALT1).bat'
    engine.write_text(BAT_V2, encoding='utf-8')
    archive = tmp_path / 'zapret-discord-youtube-2.0.0.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('zapret/bin/winws2.exe', b'mz-binary')
        z.writestr('zapret/bin/tls_clienthello_www_google_com.bin', b'binres')
        z.writestr('zapret/lua/zapret-lib.lua', b'-- lua')
        z.writestr('zapret/lists/list-general.txt', b'example.org')
        z.writestr('zapret/general (ALT1).bat', BAT_V2)
    digest = am.sha256_file(archive)
    dest = am.ensure_zapret(base_dir=tmp_path / 'engines', version='2.0.0',
                            url=archive.as_uri(), expected_sha=digest,
                            progress=lambda message: None)
    assert dest.name == 'zapret-2.0.0'
    assert fa.detect_bundle_kind(dest) == '2.0.0'
    assert am.engine_integrity(dest, release_sha=digest) == 'verified'
    manifest = json.loads((dest / am.ENGINE_MANIFEST).read_text(encoding='utf-8'))
    assert manifest['schema'] == 1
    assert manifest['archive_sha256'] == digest
    assert 'lua/zapret-lib.lua' in manifest['resources']
    assert (dest / 'LICENSE.txt').is_file()  # bundled fallback with SHA check
    # Cached verified bundle must never hit the network.
    monkeypatch.setattr('urllib.request.urlopen',
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError('network')))
    again = am.ensure_zapret(base_dir=tmp_path / 'engines', version='2.0.0',
                             url=archive.as_uri(), expected_sha=digest)
    assert again == dest
    # Tampering with a Lua resource invalidates the cache.
    (dest / 'lua' / 'zapret-lib.lua').write_bytes(b'tampered')
    assert am.engine_integrity(dest, release_sha=digest) == 'tampered'


def test_settings_winws_version_and_v2_modes():
    defaults = Settings()
    assert defaults.winws_version == 'latest'
    assert defaults.flowseal_update_check is True
    assert _validate_settings_fields({'winws_version': 'latest'})['winws_version'] == 'latest'
    assert _validate_settings_fields({'winws_version': '2.0.0'})['winws_version'] == '2.0.0'
    for mode in ('alt14', 'fake_tls_auto_alt4'):
        assert _validate_settings_fields({'dpi_mode': mode})['dpi_mode'] == mode
    for bad in ('2.0', 'v2.0.0', '../2.0.0', ''):
        with pytest.raises(ValueError, match='Неизвестная версия WinWS'):
            _validate_settings_fields({'winws_version': bad})
    with pytest.raises(ValueError, match='Некорректная текстовая настройка'):
        _validate_settings_fields({'winws_version': 20})
    # Even an empty catalog falls back to the built-in verified official pins.
    assert am.resolve_release('latest', catalog={})[0] == am.latest_release()[0] == '2.0.0'
    with pytest.raises(ValueError, match='не найдена среди официальных релизов'):
        am.resolve_release('9.9.9')
    with pytest.raises(ValueError, match='Неизвестная версия WinWS'):
        am.resolve_release('v2.0.0')


def _app(monkeypatch, *, auto: bool, version: str = 'latest'):
    from vorqeli_connect import app as app_module
    calls = {'ensure': [], 'fetch': 0}

    def fake_fetch():
        calls['fetch'] += 1
        return {'2.0.0': ('https://github.com/Flowseal/zapret-discord-youtube/releases/'
                          'download/2.0.0/zapret-discord-youtube-2.0.0.zip', 'd' * 64)}

    def fake_ensure(**kwargs):
        calls['ensure'].append(kwargs)
        return Path('cache') / ('zapret-' + kwargs.get('version', '?'))

    monkeypatch.setattr(am, 'fetch_releases', fake_fetch)
    monkeypatch.setattr(am, 'ensure_zapret', fake_ensure)
    monkeypatch.setattr(am, 'engine_cache_root', lambda: Path('definitely-missing-cache'))
    ctx = NS(events=queue.Queue(),
             settings=NS(flowseal_update_check=auto, winws_version=version,
                         desired_enabled=False))
    return app_module.ConnectApp, ctx, calls


def _run(fn, monkeypatch, *, auto: bool, version: str = 'latest'):
    cls, ctx, calls = _app(monkeypatch, auto=auto, version=version)
    threads = []

    class FakeThread:
        def __init__(self, target=None, daemon=None, name=None):
            self.target = target
            self.daemon = daemon
            self.name = name
            threads.append(self)

        def start(self):
            self.target()

    monkeypatch.setattr(threading, 'Thread', FakeThread)
    fn(cls, ctx)
    return ctx, calls, threads


def test_auto_update_toggle_gates_startup_download(monkeypatch):
    def call(cls, ctx):
        cls._check_flowseal_upstream(ctx)
    ctx, calls, threads = _run(call, monkeypatch, auto=False)
    assert threads == []
    assert calls['fetch'] == 0 and calls['ensure'] == []

    ctx, calls, threads = _run(call, monkeypatch, auto=True)
    assert len(threads) == 1
    assert calls['ensure'], 'expected verified cache miss to download latest release'
    kwargs = calls['ensure'][0]
    assert kwargs['version'] == '2.0.0'
    assert kwargs['expected_sha'] == 'd' * 64
    assert kwargs['url'].startswith('https://github.com/Flowseal/')
    messages = []
    while not ctx.events.empty():
        messages.append(ctx.events.get()[1])
    assert any('2.0.0' in message and 'SHA-256' in message for message in messages)


def test_explicit_version_forced_update_and_failure_are_honest(monkeypatch):
    def call_forced(cls, ctx):
        cls._check_flowseal_upstream(ctx, forced=True)
    ctx, calls, _ = _run(call_forced, monkeypatch, auto=False, version='1.10.4')
    # forced ignores the toggle; explicit pin resolves via built-in official pin
    assert calls['ensure'] and calls['ensure'][0]['version'] == '1.10.4'
    assert calls['ensure'][0]['expected_sha'] == am.KNOWN_RELEASES['1.10.4'][1]

    def failing(**kwargs):
        raise ValueError('Не совпадает контрольная сумма архива Flowseal')
    cls, ctx, _ = _app(monkeypatch, auto=True)
    monkeypatch.setattr(am, 'ensure_zapret', failing)
    threads = []

    class FakeThread:
        def __init__(self, target=None, daemon=None, name=None):
            self.target = target
            threads.append(self)

        def start(self):
            self.target()

    monkeypatch.setattr(threading, 'Thread', FakeThread)
    cls._check_flowseal_upstream(ctx)
    assert len(threads) == 1
    messages = []
    while not ctx.events.empty():
        messages.append(ctx.events.get()[1])
    assert any('Не удалось обновить Flowseal' in m and 'контрольная сумма' in m
               for m in messages)


def test_offline_catalog_falls_back_to_builtin_pins(monkeypatch):
    def broken_fetch():
        raise OSError('offline')
    cls, ctx, calls = _app(monkeypatch, auto=True)
    monkeypatch.setattr(am, 'fetch_releases', broken_fetch)
    monkeypatch.setattr(am, 'engine_cache_root', lambda: Path('missing-cache-xyz'))
    loaded = []

    def fake_ensure(**kwargs):
        loaded.append(kwargs)
        return Path('cache')

    monkeypatch.setattr(am, 'ensure_zapret', fake_ensure)
    from vorqeli_connect.app import ConnectApp

    class T:
        def __init__(self, target=None, daemon=None, name=None):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(threading, 'Thread', T)
    ConnectApp._check_flowseal_upstream(ctx)
    assert loaded and loaded[0]['version'] == '2.0.0'
    assert loaded[0]['expected_sha'] == am.KNOWN_RELEASES[am.latest_release()[0]][1]


def test_settings_ui_exposes_version_and_auto_update_without_mutation(monkeypatch):
    from vorqeli_connect import native_ui as ui
    from tests.test_native_ui_v401 import FakeApp

    app = FakeApp()
    app.settings.winws_version = '2.0.0'
    app.settings.flowseal_update_check = False
    app.selected_page = 'Настройки'
    monkeypatch.setattr(ui.Scene, 'logo', lambda *args: True)
    before = vars(app.settings).copy()
    ui.draw(app)
    assert vars(app.settings) == before and not app.actions
    labels = [label for _, _, label in app._controls]
    assert any('WinWS: 2.0.0' in label for label in labels)
    assert any('Автообновление: выкл' in label for label in labels)
    pos = next(i for i, (_, _, label) in enumerate(app._controls)
               if 'Автообновление:' in label)
    app._controls[pos][1]()
    assert app.settings.flowseal_update_check is True


def test_ipset_loaded_uses_verified_backup_when_shipped_list_is_sentinel(tmp_path, monkeypatch):
    from vorqeli_connect import flowseal_service as fs
    from vorqeli_connect import unified
    from vorqeli_connect.engine_adapters import LaunchSpec

    for kind in ('1.10.4', '2.0.0'):
        bundle = fixture_v2(tmp_path / kind) if kind == '2.0.0' else None
        if bundle is None:
            bundle = tmp_path / kind
            (bundle / 'lists').mkdir(parents=True)
        (bundle / 'lists/ipset-all.txt').write_text(fs.IPSET_NONE_CIDR + '\n')
        backup = bundle / 'lists/ipset-all.txt.backup'
        backup.write_text('1.1.1.0/24\n8.8.8.0/24\n', encoding='ascii')
        assert fs.prepare_ipset_override('loaded', tmp_path / 'unused',
                                         bundle=bundle) == backup
        # Without a backup the shipped file stays authoritative (old behaviour).
        backup.unlink()
        assert fs.prepare_ipset_override('loaded', tmp_path / 'unused',
                                         bundle=bundle) is None

    # A real list already in ipset-all.txt is passed through untouched.
    plain = tmp_path / 'plain'
    (plain / 'lists').mkdir(parents=True)
    (plain / 'lists/ipset-all.txt').write_text('1.1.1.1\n')
    (plain / 'lists/ipset-all.txt.backup').write_text('2.2.2.2\n')
    assert fs.prepare_ipset_override('loaded', tmp_path / 'unused', bundle=plain) is None

    # End-to-end: UnifiedController passes the backup file on the WinWS argv.
    bundle = fixture_v2(tmp_path / 'e2e' / '2.0.0')
    (bundle / 'lists/ipset-all.txt').write_text(fs.IPSET_NONE_CIDR + '\n')
    backup = bundle / 'lists/ipset-all.txt.backup'
    backup.write_text('1.1.1.0/24\n', encoding='ascii')
    monkeypatch.setattr(unified, 'APP_DIR', tmp_path / 'app')
    seen = []
    monkeypatch.setattr(unified, 'build_dpi_spec',
                        lambda folder, mode, **kw: (seen.append((folder, mode, kw)),
                                                    LaunchSpec((mode,), folder, mode))[1])
    ctrl = unified.UnifiedController(Settings(ipset_mode='loaded'))
    ctrl._dpi_spec(bundle, 'alt1')
    assert seen and seen[0][2]['ipset_override'] == backup



def test_native_ui_alt_captions_follow_installed_bundle_kind(monkeypatch):
    """2.0.0 captions show ALT1–ALT14; 1.10.4 / test doubles keep ALT1–ALT13."""
    from vorqeli_connect import native_ui as ui
    from test_native_ui_v401 import FakeApp

    monkeypatch.setattr(ui.Scene, 'logo', lambda *args: True)
    monkeypatch.setattr(ui.Scene, 'brand_icon', lambda *args: True)
    shown = []
    old = ui.Scene.txt

    def watch(self, x, y, value, *args, **kwargs):
        shown.append(str(value))
        return old(self, x, y, value, *args, **kwargs)

    monkeypatch.setattr(ui.Scene, 'txt', watch)

    def render(page, v2):
        shown.clear()
        app = FakeApp()
        if v2:
            app._installed_bundle = lambda: ('2.0.0', Path('bundle'))
        app.selected_page = page
        ui.draw(app)
        return list(shown)

    for page, key, tail in (('Главная', 'Профили ALT1', '–ALT13'),
                            ('О проекте', 'Стратегии ALT1', '–ALT13'),
                            ('Сеть и стратегии', 'Выбрано: AUTO ALT1', '–13')):
        v1 = render(page, False)
        v2 = render(page, True)
        assert any(key + tail in text for text in v1), (page, v1)
        assert any(key + tail.replace('13', '14') in text for text in v2), (page, v2)
        assert not any(key + tail.replace('13', '14') in text for text in v1), (page, v1)

    # Network grid itself stays 13 buttons for 1.10.4 and adds ALT14 for 2.0.0.
    app = FakeApp()
    app.selected_page = 'Сеть и стратегии'
    ui.draw(app)
    labels = [label for _, _, label in app._controls]
    assert 'ALT13' in labels and 'ALT14' not in labels
    app = FakeApp()
    app._installed_bundle = lambda: ('2.0.0', Path('bundle'))
    app.selected_page = 'Сеть и стратегии'
    ui.draw(app)
    labels = [label for _, _, label in app._controls]
    assert 'ALT13' in labels and 'ALT14' in labels and 'АВТО 1–14' in labels


def test_support_report_reports_version_and_alt14():
    from vorqeli_connect.support_report import build_report
    from vorqeli_connect.unified import ConnectionReport

    r = build_report(Settings(winws_version='2.0.0', dpi_mode='alt14'),
                     ConnectionReport('connected', 'on', 'on', 'off'), [], '0.41.0')
    assert r['winws_version'] == '2.0.0'
    assert r['dpi_mode'] == 'alt14'
    assert build_report(Settings(), ConnectionReport('off', 'off', 'off', 'off'),
                        [], '0.41.0')['winws_version'] == 'latest'
    bad = Settings()
    bad.winws_version = '2.0.0; rm -rf'
    assert build_report(bad, ConnectionReport('off', 'off', 'off', 'off'),
                        [], '0.41.0')['winws_version'] == 'unknown'
