"""Two-engine design and safe upgrade checks. No Windows networking touched."""
from __future__ import annotations

import json
from pathlib import Path

from vorqeli_connect.config import Settings, load_settings
from vorqeli_connect import doctor, native_ui
from vorqeli_connect.assets_manager import ZAPRET_TAG


def test_new_profiles_default_to_two_engines():
    settings = Settings()
    assert settings.connect_dpi is True
    assert settings.connect_telegram is True
    assert settings.connect_dns is False


def test_upgrading_legacy_profile_never_reactivates_geohide(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps({
        'connect_dns': True, 'connect_dpi': False,
        'connect_telegram': True, 'desired_enabled': True,
        'dpi_mode': 'alt5',
    }), encoding='utf-8')
    restored = load_settings(path)
    assert restored.connect_dns is False
    assert restored.connect_dpi is False
    assert restored.connect_telegram is True
    assert restored.desired_enabled is True
    assert restored.dpi_mode == 'alt5'


def test_recovered_backup_also_disables_legacy_hosts(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text('{invalid', encoding='utf-8')
    path.with_suffix('.bak').write_text(
        json.dumps({'connect_dns': True, 'connect_dpi': True}),
        encoding='utf-8')
    restored = load_settings(path)
    assert restored.connect_dns is False
    assert restored.desired_enabled is False


def test_doctor_lists_exactly_two_user_selectable_engines():
    report = doctor.create_report(
        Settings(), is_windows=True, admin=False,
        tray_available=False, telegram_available=True, dpi_available=True,
        dns_backup_present=True,
    )
    assert report['modules_selected'] == {'dpi': True, 'telegram': True}
    assert report['dns_recovery_pending'] is True


def test_diagnostics_points_to_pinned_winws_release():
    import inspect
    source = inspect.getsource(doctor.collect_report)
    assert "('zapret-' + ZAPRET_TAG)" in source
    assert ZAPRET_TAG == '1.10.4'


def test_frosted_background_is_cached_and_not_flat():
    image = native_ui._atmosphere()
    assert image.size == (native_ui.W, native_ui.H)
    assert native_ui._atmosphere() is image
    assert image.getpixel((5, 5)) != image.getpixel((800, 480))
    assert native_ui.C['strong'] == '#E9EAEE'


def test_runtime_rejects_programmatically_reenabled_legacy_geohide(monkeypatch):
    from vorqeli_connect import unified
    requested = []
    monkeypatch.setattr(unified, 'enable_hosts_only', lambda: requested.append('hosts'))
    monkeypatch.setattr(unified, 'save_settings', lambda settings: None)
    settings = Settings(connect_dpi=False, connect_telegram=False, connect_dns=True,
                        launch_at_startup=False)
    controller = unified.UnifiedController(settings)
    result = controller.connect()
    assert settings.connect_dns is False
    assert result.dns == 'off'
    assert requested == []


def test_saving_legacy_true_never_persists_geohide(tmp_path):
    from vorqeli_connect.config import save_settings
    path = tmp_path / 'settings.json'
    save_settings(Settings(connect_dns=True), path)
    assert json.loads(path.read_text(encoding='utf-8'))['connect_dns'] is False


def _legacy_ui(monkeypatch, hosts_file, journal):
    from types import SimpleNamespace
    from vorqeli_connect import app as window, hosts_connection
    monkeypatch.setattr(window, 'hosts_path', lambda: hosts_file)
    monkeypatch.setattr(window, 'is_admin', lambda: True)
    monkeypatch.setattr(hosts_connection, 'hosts_path', lambda: hosts_file)
    monkeypatch.setattr(hosts_connection, 'HOSTS_JOURNAL', journal)
    dialogs = []
    monkeypatch.setattr(window.messagebox, 'showinfo',
                        lambda *args, **kw: dialogs.append(('info', args)))
    monkeypatch.setattr(window.messagebox, 'showwarning',
                        lambda *args, **kw: dialogs.append(('warning', args)))
    monkeypatch.setattr(window.messagebox, 'showerror',
                        lambda *args, **kw: dialogs.append(('error', args)))
    fake = SimpleNamespace(settings=Settings(desired_enabled=False),
                           _quitting=False, running_job=False,
                           _disconnecting=False, detail='', _draw=lambda: None)
    return window, fake, dialogs


def test_legacy_optional_hosts_cleaned_with_explicit_confirm_and_manual_lines_kept(tmp_path, monkeypatch):
    from vorqeli_connect.hosts_overlay import START, END
    hosts_file = tmp_path / 'hosts'
    original = '127.0.0.1 localhost\\n9.9.9.9 custom.example.org\\n'
    hosts_file.write_text(original + START + '\\n1.1.1.1 discord.com\\n' + END + '\\n', encoding='utf-8')
    window, fake, dialogs = _legacy_ui(monkeypatch, hosts_file, tmp_path / 'missing-journal')
    monkeypatch.setattr(window.messagebox, 'askyesno', lambda *a, **kw: True)
    window.ConnectApp._restore_legacy_hosts(fake)
    assert hosts_file.read_text(encoding='utf-8') == original
    assert dialogs[-1][0] == 'info'


def test_old_hosts_cleanup_requires_confirmation_and_off_state(tmp_path, monkeypatch):
    from vorqeli_connect.hosts_overlay import START, END
    hosts_file = tmp_path / 'hosts'
    initial = '127.0.0.1 localhost\\n' + START + '\\n8.8.8.8 test.example.org\\n' + END + '\\n'
    hosts_file.write_text(initial, encoding='utf-8')
    window, fake, dialogs = _legacy_ui(monkeypatch, hosts_file, tmp_path / 'journal')
    monkeypatch.setattr(window.messagebox, 'askyesno', lambda *a, **kw: False)
    window.ConnectApp._restore_legacy_hosts(fake)
    assert hosts_file.read_text(encoding='utf-8') == initial
    fake.settings.desired_enabled = True
    window.ConnectApp._restore_legacy_hosts(fake)
    assert hosts_file.read_text(encoding='utf-8') == initial
    assert dialogs[-1][0] == 'warning'


def test_verified_legacy_geohide_rollback_works_offline(tmp_path, monkeypatch):
    from vorqeli_connect import geohide_hosts_feed as feed
    hosts_file = tmp_path / 'hosts'
    journal = tmp_path / 'geohide-journal.json'
    original = '127.0.0.1 localhost\\n'
    hosts_file.write_text(original, encoding='utf-8')
    sample = ('### geohide.ru: hosts file\\n'
              '# Последнее обновление: 20.10.2026 04:56:02\\n'
              '# Регион серверов: RU\\n'
              '8.8.8.8 restore.example.org\\n'
              '### geohide.ru: end hosts file\\n')
    feed.apply(hosts_file, feed.parse_official(sample, min_domains=1), journal)
    window, fake, dialogs = _legacy_ui(monkeypatch, hosts_file, journal)
    monkeypatch.setattr(window.messagebox, 'askyesno', lambda *a, **kw: True)
    window.ConnectApp._restore_legacy_hosts(fake)
    assert hosts_file.read_text(encoding='utf-8') == original
    assert not journal.exists()
    assert dialogs[-1][0] == 'info'
