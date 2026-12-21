"""Official Flowseal zapret releases: catalog, SHA-256 verify, safe extract.

Only stable GitHub releases of the official Flowseal repository are eligible.
Every archive is downloaded from the exact official release URL and verified
against GitHub's published ``digest`` (SHA-256) before extraction. Archives are
unpacked as data; VORQELI never executes a .bat or service.bat.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from .config import APP_DIR
from .flowseal_alts import (
    EXTRA_PROFILE_FILES, EXTRA_PROFILE_FILES_V2, PROFILE_TABLES, alt_filename,
    detect_bundle_kind,
)

FLOWSEAL_REPO = 'Flowseal/zapret-discord-youtube'
ZAPRET_TAG = '1.10.4'
ZAPRET_URL = ('https://github.com/Flowseal/zapret-discord-youtube/releases/download/'
              '1.10.4/zapret-discord-youtube-1.10.4.zip')
ZAPRET_SHA256 = '291af673bd0238506f9548e0e94ca0abf244000f4c9a06960544fb01c5f97b34'
# Stable releases verified at build time; used offline and as safe fallbacks.
KNOWN_RELEASES = {
    '1.10.4': (ZAPRET_URL, ZAPRET_SHA256),
    '2.0.0': ('https://github.com/Flowseal/zapret-discord-youtube/releases/download/'
              '2.0.0/zapret-discord-youtube-2.0.0.zip',
              'd684dd566ff286a4c4fc5615e06455058859f01e98142e2853468a9509ac3d70'),
}
ZAPRET_RELEASES_API = (
    'https://api.github.com/repos/Flowseal/zapret-discord-youtube/releases?per_page=40')
MAX_METADATA_BYTES = 1024 * 1024
MAX_DOWNLOAD_BYTES = 30 * 1024 * 1024
MAX_EXTRACT_BYTES = 140 * 1024 * 1024
ENGINE_MANIFEST = '.vorqeli-engine-manifest.json'
FLOWSEAL_LICENSE_RESOURCE = 'Flowseal-zapret-1.10.3-LICENSE.txt'
FLOWSEAL_LICENSE_SHA256 = 'fe3983a1e91206ad1a530bcfae01fad207020cb61882edd62c1e3cb5f8d5d430'
# Executables and loadable resources are pinned by the manifest. The upstream
# ZIP omits LICENSE.txt; VORQELI bundles the exact official MIT license.
EXECUTABLE_SUFFIXES = frozenset({'.exe', '.dll', '.sys'})
VERSION_TAG = re.compile(r'^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$')
DIGEST_PATTERN = re.compile(r'^sha256:([0-9a-fA-F]{64})$')


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(256 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def safe_extract_zip(archive: Path, target: Path) -> None:
    """Reject traversal, symlinks, oversized archives; no extraction outside target."""
    target.mkdir(parents=True, exist_ok=True)
    total = 0
    with zipfile.ZipFile(archive) as z:
        files = z.infolist()
        if len(files) > 5000:
            raise ValueError('Слишком много файлов в архиве')
        for info in files:
            name = info.filename.replace('\\', '/')
            parts = name.split('/')
            if (name.startswith('/') or '..' in parts or
                    any(':' in p for p in parts) or not name or
                    (info.external_attr >> 16) & stat.S_IFMT(0o170000) == stat.S_IFLNK):
                raise ValueError('Небезопасное содержимое архива')
            total += info.file_size
            if total > MAX_EXTRACT_BYTES:
                raise ValueError('Архив превышает лимит распаковки')
        for info in files:
            out = target.joinpath(*info.filename.replace('\\', '/').split('/'))
            if info.is_dir():
                out.mkdir(parents=True, exist_ok=True)
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as reader, out.open('wb') as writer:
                shutil.copyfileobj(reader, writer, length=256 * 1024)


def _engine_binaries(root: Path) -> dict[str, str]:
    """Hash binary files without following symlinks or traversing outside root."""
    binary_dir = root / 'bin'
    if not binary_dir.is_dir() or binary_dir.is_symlink():
        raise ValueError('Папка bin отсутствует или является ссылкой')
    result = {}
    for entry in sorted(binary_dir.iterdir()):
        if entry.is_symlink():
            raise ValueError('Символьные ссылки в пакете DPI запрещены')
        if entry.is_file() and entry.suffix.lower() in EXECUTABLE_SUFFIXES:
            result[f'bin/{entry.name}'] = sha256_file(entry)
    if 'bin/winws.exe' not in result and 'bin/winws2.exe' not in result:
        raise ValueError('В пакете DPI отсутствует winws.exe или winws2.exe')
    return result


def _engine_resources(root: Path) -> dict[str, str]:
    """Pin payload .bin files and Lua modules loaded by winws/winws2.

    Only the two data directories Flowseal ships are hashed; synthetic ZIPs
    without those directories yield an empty mapping.
    """
    result: dict[str, str] = {}
    for folder, suffix in (('bin', '.bin'), ('lua', '.lua')):
        directory = root / folder
        if directory.is_symlink():
            raise ValueError('Символьные ссылки в пакете DPI запрещены')
        if not directory.is_dir():
            continue
        for entry in sorted(directory.iterdir()):
            if entry.is_symlink():
                raise ValueError('Символьные ссылки в пакете DPI запрещены')
            if entry.is_file() and entry.suffix.lower() == suffix:
                result[f'{folder}/{entry.name}'] = sha256_file(entry)
    return result


def _engine_profiles(root: Path) -> dict[str, str]:
    """Pin original ALT/direct script bytes; never execute a .bat.

    The tiny synthetic ZIPs in offline tests lack scripts; a real release has
    the full set for its generation (1.10.4: 13 ALT + 9 extra, 2.0.0: 14 + 10).
    A partial profile set is rejected.
    """
    kind = detect_bundle_kind(root)
    alt_modes = PROFILE_TABLES[kind]['alt']
    extras = EXTRA_PROFILE_FILES_V2 if kind == '2.0.0' else EXTRA_PROFILE_FILES
    result = {}
    for mode in alt_modes:
        path = root / alt_filename(mode, kind)
        if path.is_symlink():
            raise ValueError('Ссылка вместо профиля ALT')
        if path.is_file():
            result[mode] = sha256_file(path)
    if result and len(result) != len(alt_modes):
        raise ValueError('Неполный комплект Flowseal ALT')
    additional = {}
    for mode, filename in extras.items():
        file = root / filename
        if file.is_symlink():
            raise ValueError('Ссылка вместо официального профиля Flowseal')
        if file.is_file():
            additional[mode] = sha256_file(file)
    if additional and len(additional) != len(extras):
        raise ValueError('Неполный комплект дополнительных профилей Flowseal')
    result.update(additional)
    return result


def write_engine_manifest(root: Path, *, release_sha: str = ZAPRET_SHA256) -> None:
    """Call only on unpacked contents of a SHA-verified official release."""
    payload = {'schema': 1, 'source': FLOWSEAL_REPO,
               'archive_sha256': release_sha.lower(),
               'binaries': _engine_binaries(root),
               'resources': _engine_resources(root),
               'profiles': _engine_profiles(root)}
    path = root / ENGINE_MANIFEST
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def engine_integrity(root: Path, *, release_sha: str = ZAPRET_SHA256) -> str:
    """Offline status: verified, missing, legacy, tampered. Never downloads.

    Manifest originates in a known-good ZIP, but is only tamper-resistant if
    the containing directory is protected by OS ACLs (installed Program Files).
    """
    if not root.is_dir():
        return 'missing'
    path = root / ENGINE_MANIFEST
    if not path.is_file() or path.is_symlink():
        return 'legacy'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if (not isinstance(data, dict) or data.get('schema') != 1 or
                data.get('source') != FLOWSEAL_REPO or
                data.get('archive_sha256') != release_sha.lower()):
            return 'tampered'
        hashes = data.get('binaries')
        if (not isinstance(hashes, dict) or not hashes or
                not ({'bin/winws.exe', 'bin/winws2.exe'} & set(hashes))):
            return 'tampered'
        # Exact equality catches extra executables/drivers inserted into bin.
        present = _engine_binaries(root)
        if any(not isinstance(h, str) or len(h) != 64 for h in hashes.values()):
            return 'tampered'
        if present != hashes or data.get('profiles', {}) != _engine_profiles(root):
            return 'tampered'
        # Older synthetic manifests lack the resources key; still compare any
        # present payload/Lua modules against what the manifest recorded.
        resources = data.get('resources', {})
        if not isinstance(resources, dict) or any(
                not isinstance(h, str) or len(h) != 64 for h in resources.values()):
            return 'tampered'
        return 'verified' if resources == _engine_resources(root) else 'tampered'
    except (OSError, ValueError, UnicodeError, TypeError):
        return 'tampered'


def find_bundle(root: Path) -> Path:
    candidates = [
        p.parent.parent for exe in ('winws.exe', 'winws2.exe')
        for p in root.rglob(exe) if p.parent.name.lower() == 'bin']
    for path in sorted(set(candidates)):
        if (path / 'lists/list-general.txt').is_file():
            return path
    raise ValueError(
        'В официальном архиве не найдены bin/winws.exe (или bin/winws2.exe) '
        'и lists/list-general.txt')


def engine_cache_root() -> Path:
    """Use an administrator-protected location for privileged scheduled launches.

    The installer places the EXE under Program Files with Windows' standard
    restrictive ACLs. Never run a user-writable cached EXE from that scheduled
    task. Portable/source development retains per-user caching; production
    installer is the supported unattended-start mode.
    """
    if os.name == 'nt' and getattr(sys, 'frozen', False):
        from .startup import trusted_install_path
        if trusted_install_path():
            return Path(sys.executable).resolve().parent / 'engines'
    return APP_DIR / 'engines'


# --- Official release catalog ---------------------------------------------

def _official_asset_url(tag: str) -> str:
    return (f'https://github.com/{FLOWSEAL_REPO}/releases/download/'
            f'{tag}/zapret-discord-youtube-{tag}.zip')


def _parse_release(entry) -> tuple[str, str, str] | None:
    """Return (tag, asset url, sha256) for a valid stable release entry."""
    if not isinstance(entry, dict):
        return None
    if entry.get('draft') is not False or entry.get('prerelease') is not False:
        return None
    tag = entry.get('tag_name')
    if not isinstance(tag, str) or not VERSION_TAG.fullmatch(tag):
        return None
    assets = entry.get('assets')
    if not isinstance(assets, list):
        return None
    expected_name = f'zapret-discord-youtube-{tag}.zip'
    matches = [a for a in assets if isinstance(a, dict) and a.get('name') == expected_name]
    if len(matches) != 1:
        return None
    asset = matches[0]
    digest = asset.get('digest')
    found = DIGEST_PATTERN.fullmatch(digest) if isinstance(digest, str) else None
    if not found:
        return None
    url = _official_asset_url(tag)
    if asset.get('browser_download_url') != url:
        return None
    size = asset.get('size')
    if type(size) is not int or not 1 <= size <= MAX_DOWNLOAD_BYTES:
        return None
    return tag, url, found.group(1).lower()


def parse_releases(payload) -> dict[str, tuple[str, str]]:
    """Map stable version tag -> (official url, sha256) from GitHub API JSON."""
    if not isinstance(payload, list):
        raise ValueError('Некорректный ответ GitHub Releases Flowseal')
    catalog: dict[str, tuple[str, str]] = {}
    for entry in payload:
        parsed = _parse_release(entry)
        if parsed:
            tag, url, sha = parsed
            catalog[tag] = (url, sha)
    return catalog


def fetch_releases(*, timeout: int = 12, open_url=None) -> dict[str, tuple[str, str]]:
    """Read the official Flowseal releases API (metadata only, no downloads)."""
    if type(timeout) is not int or not 1 <= timeout <= 30:
        raise ValueError('Неверное время проверки обновления')
    request = urllib.request.Request(ZAPRET_RELEASES_API, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'VORQELI-Connect/0.41',
        'X-GitHub-Api-Version': '2022-11-28',
    })
    opener = open_url or urllib.request.urlopen
    with opener(request, timeout=timeout) as response:
        content = response.read(MAX_METADATA_BYTES + 1)
    if len(content) > MAX_METADATA_BYTES:
        raise ValueError('Слишком большой ответ GitHub о релизах Flowseal')
    try:
        payload = json.loads(content)
    except (ValueError, UnicodeError) as exc:
        raise ValueError('Некорректные данные релизов Flowseal') from exc
    catalog = parse_releases(payload)
    if not catalog:
        raise ValueError('Не найдено стабильных релизов Flowseal с SHA-256')
    return catalog


def _version_key(tag: str) -> tuple[int, int, int]:
    return tuple(map(int, tag.split('.')))


def latest_release(catalog: dict[str, tuple[str, str]] | None = None
                   ) -> tuple[str, str, str]:
    """Highest stable version from the catalog (falls back to built-in pins)."""
    catalog = dict(KNOWN_RELEASES if catalog is None else catalog)
    for tag, value in KNOWN_RELEASES.items():
        catalog.setdefault(tag, value)
    tag = max(catalog, key=_version_key)
    url, sha = catalog[tag]
    return tag, url, sha


def resolve_release(version: str | None = None, *, catalog=None) -> tuple[str, str, str]:
    """Resolve 'latest' or an explicit version to (tag, url, sha256)."""
    if catalog is not None:
        merged = dict(catalog)
        for tag, value in KNOWN_RELEASES.items():
            merged.setdefault(tag, value)
    else:
        merged = dict(KNOWN_RELEASES)
    if version in (None, 'latest'):
        return latest_release(merged)
    if not isinstance(version, str) or not VERSION_TAG.fullmatch(version):
        raise ValueError('Неизвестная версия WinWS')
    if version not in merged:
        raise ValueError('Версия Flowseal ' + version + ' не найдена среди официальных релизов')
    url, sha = merged[version]
    return version, url, sha


def ensure_zapret(*, progress=None, base_dir: Path | None = None,
                  version: str | None = None, url: str | None = None,
                  expected_sha: str | None = None,
                  catalog=None) -> Path:
    """Install a SHA-verified official release into engines/zapret-<version>.

    Backward compatible: callers that pass no version/url/sha keep the pinned
    1.10.4 release and cache directory. An explicit version uses the release
    catalog (or built-in official pins when offline).
    """
    if version is None:
        # Backward-compatible pinned default; an explicit url/sha still overrides.
        tag = ZAPRET_TAG
        url = url or ZAPRET_URL
        expected_sha = expected_sha or ZAPRET_SHA256
    elif version == 'latest':
        tag, catalog_url, catalog_sha = resolve_release('latest', catalog=catalog)
        url = url or catalog_url
        expected_sha = expected_sha or catalog_sha
    elif isinstance(version, str) and VERSION_TAG.fullmatch(version):
        tag = version
        if url is None and expected_sha is None:
            _, catalog_url, catalog_sha = resolve_release(tag, catalog=catalog)
            url, expected_sha = catalog_url, catalog_sha
        else:
            url = url or _official_asset_url(tag)
            expected_sha = expected_sha or resolve_release(tag, catalog=catalog)[2]
    else:
        raise ValueError('Неизвестная версия WinWS')
    if not VERSION_TAG.fullmatch(tag) or not expected_sha:
        raise ValueError('Неизвестная версия WinWS')
    dest = (base_dir if base_dir is not None else engine_cache_root()) / ('zapret-' + tag)
    cache_status = engine_integrity(dest, release_sha=expected_sha)
    if (cache_status == 'verified' and
            (dest / 'lists/list-general.txt').is_file() and
            (dest / 'LICENSE.txt').is_file()):
        return dest
    if progress and cache_status in ('legacy', 'tampered'):
        progress('DPI-кеш не подтверждён: повторная загрузка официального пакета…')
    if progress:
        progress('Загрузка официального DPI-пакета ' + tag + '…')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='vorqeli-', dir=str(dest.parent)) as t:
        temp = Path(t)
        archive = temp / 'engine.zip'
        request = urllib.request.Request(url, headers={'User-Agent': 'VORQELI-Connect/0.41.0'})
        size = 0
        with urllib.request.urlopen(request, timeout=25) as response, archive.open('wb') as stream:
            while block := response.read(64 * 1024):
                size += len(block)
                if size > MAX_DOWNLOAD_BYTES:
                    raise ValueError('Превышен лимит размера загрузки')
                stream.write(block)
        if sha256_file(archive) != expected_sha.lower():
            raise ValueError('Не совпадает контрольная сумма архива Flowseal. Загрузка отклонена.')
        if progress:
            progress('Проверка и распаковка DPI-пакета…')
        unpack = temp / 'unpacked'
        safe_extract_zip(archive, unpack)
        found = find_bundle(unpack)
        staged = dest.parent / '.zapret-installing'
        if staged.exists():
            shutil.rmtree(staged)
        shutil.copytree(found, staged)
        # Flowseal's release ZIP may omit LICENSE.txt despite the tagged source
        # including it. Never fabricate a license or weaken SHA validation:
        # bundle the exact, SHA-pinned official LICENSE.txt in the app.
        # The upstream 1.10.4/2.0.0 license is byte-identical to 1.10.3.
        license_path = staged / 'LICENSE.txt'
        if not license_path.exists():
            # Package resources are installed with pip and collected into the
            # frozen app. Do not derive paths from site-packages/../../.
            resource = Path(__file__).resolve().parent / FLOWSEAL_LICENSE_RESOURCE
            if not resource.is_file() or sha256_file(resource) != FLOWSEAL_LICENSE_SHA256:
                raise RuntimeError('Лицензия Flowseal отсутствует или повреждена; установка DPI отменена')
            shutil.copyfile(resource, license_path)
        write_engine_manifest(staged, release_sha=expected_sha)
        if engine_integrity(staged, release_sha=expected_sha) != 'verified':
            raise RuntimeError('Не удалось проверить распакованный DPI-движок')
        # Only replace a previous cache AFTER the new release was fully
        # validated. Keep the old cache if download/verification fails.
        if dest.exists():
            retired = dest.parent / '.zapret-retired'
            if retired.exists():
                shutil.rmtree(retired)
            dest.rename(retired)
            try:
                staged.rename(dest)
            except Exception:
                retired.rename(dest)
                raise
            try:
                shutil.rmtree(retired)
            except OSError:
                pass  # A loaded driver or antivirus can temporarily lock files.
        else:
            staged.rename(dest)
    return dest
