"""Safely derive winws / winws2 argv from official Flowseal batch profiles.

Never execute CMD, .bat, service.bat or shell commands. The only executable is
bin/winws.exe (Flowseal 1.10.x) or bin/winws2.exe (Flowseal 2.x) inside the
archive whose SHA-256 was verified by assets_manager. Supported placeholders
and token syntax are allow-listed; anything else fails closed. Optional
game-specific filters and the YouTube WS helper block are expanded in-process
because service.bat is deliberately NOT executed.
"""
from __future__ import annotations

import re
from pathlib import Path
from .flowseal_service import game_ports

# --- Pinned Flowseal 1.10.4 baseline (kept stable for existing settings) ----
ALT_MODES = tuple(f'alt{i}' for i in range(1, 14))
# Exact filenames from the pinned Flowseal 1.10.4 release: no user-defined
# paths, no .bat execution. AUTO deliberately excludes these profiles.
EXTRA_PROFILE_FILES = {
    'general': 'general.bat',
    'exp': 'general (EXP).bat',
    'fake_tls_auto': 'general (FAKE TLS AUTO).bat',
    'fake_tls_auto_alt': 'general (FAKE TLS AUTO ALT).bat',
    'fake_tls_auto_alt2': 'general (FAKE TLS AUTO ALT2).bat',
    'fake_tls_auto_alt3': 'general (FAKE TLS AUTO ALT3).bat',
    'simple_fake': 'general (SIMPLE FAKE).bat',
    'simple_fake_alt': 'general (SIMPLE FAKE ALT).bat',
    'simple_fake_alt2': 'general (SIMPLE FAKE ALT2).bat',
}
# An empirical trial order, NOT an assertion of universal effectiveness.
ALT_PRIORITY = ('alt2', 'alt6', 'alt11', 'alt12', 'alt13',
                'alt4', 'alt3', 'alt8', 'alt9', 'alt7', 'alt10', 'alt1', 'alt5')
assert set(ALT_MODES) == set(ALT_PRIORITY)

# --- Flowseal 2.0.0 profile catalog ----------------------------------------
ALT14_MODES = ('alt14',)
ALL_ALT_MODES = ALT_MODES + ALT14_MODES
# 2.0.0 adds ALT14 and FAKE TLS AUTO ALT4 (24 general*.bat profiles in total).
EXTRA_PROFILE_FILES_V2 = {
    **EXTRA_PROFILE_FILES,
    'fake_tls_auto_alt4': 'general (FAKE TLS AUTO ALT4).bat',
}
# ALT14 is appended once the proven 1.10.4 order is exhausted.
ALT_PRIORITY_V2 = ALT_PRIORITY + ('alt14',)

# Version-keyed profile tables. ``flowseal_alts`` selects the table from the
# actual files present in the verified bundle (winws2.exe + lua/ => 2.0.0).
PROFILE_TABLES = {
    '1.10.4': {'alt': ALT_MODES, 'extra': EXTRA_PROFILE_FILES,
               'priority': ALT_PRIORITY, 'engine': 'winws.exe'},
    '2.0.0': {'alt': ALL_ALT_MODES, 'extra': EXTRA_PROFILE_FILES_V2,
              'priority': ALT_PRIORITY_V2, 'engine': 'winws2.exe'},
}


def profile_filename(mode: str) -> str:
    if mode in ALT_MODES:
        return alt_filename(mode)
    try:
        return EXTRA_PROFILE_FILES[mode]
    except (KeyError, TypeError) as exc:
        raise ValueError('Неизвестный официальный профиль Flowseal') from exc


def alt_filename(mode: str, version: str = '1.10.4') -> str:
    table = PROFILE_TABLES.get(version, PROFILE_TABLES['1.10.4'])
    if mode not in table['alt']:
        raise ValueError('Неизвестный профиль Flowseal ALT')
    return 'general (ALT).bat' if mode == 'alt1' else f'general (ALT{int(mode[3:])}).bat'


_SCRIPT = re.compile(
    r'\bstart\s+"zapret:\s*%~n0"\s+/min\s+"%BIN%(winws2?\.exe)"\s+(.*)',
    flags=re.IGNORECASE | re.DOTALL)
_TOKEN = re.compile(r'--[a-z0-9][a-z0-9-]*(?:=(?:"[^"]*"|[^\s]+))?', re.IGNORECASE)
_OPTION = re.compile(r'--[a-z0-9][a-z0-9-]*(?:=.*)?\Z', re.IGNORECASE)
_VARIABLE = re.compile(r'%[a-zA-Z0-9_]+%')
_GAP_BEFORE = '%YoutubeWSOptions%'
_GAP_PROFILE = '%YoutubeWSProfile%'

# Options accepted from each profile generation. Anything outside the table is
# rejected: a future upstream layout cannot smuggle new switches past VORQELI.
_ALLOWED_OPTIONS = {
    '1.10.4': frozenset({
        '--wf-tcp', '--wf-udp',
        '--dpi-desync', '--dpi-desync-any-protocol', '--dpi-desync-badseq-increment',
        '--dpi-desync-cutoff', '--dpi-desync-fake-discord', '--dpi-desync-fake-http',
        '--dpi-desync-fake-quic', '--dpi-desync-fake-stun', '--dpi-desync-fake-tls',
        '--dpi-desync-fake-tls-mod', '--dpi-desync-fake-unknown',
        '--dpi-desync-fake-unknown-udp', '--dpi-desync-fakedsplit-pattern',
        '--dpi-desync-fooling', '--dpi-desync-hostfakesplit-mod',
        '--dpi-desync-repeats', '--dpi-desync-split-pos',
        '--dpi-desync-split-seqovl', '--dpi-desync-split-seqovl-pattern',
        '--filter-l3', '--filter-l7', '--filter-tcp', '--filter-udp',
        '--hostlist', '--hostlist-domains', '--hostlist-exclude',
        '--hostlist-exclude-domains', '--ip-id', '--ipset', '--ipset-exclude', '--new',
    }),
    '2.0.0': frozenset({
        '--wf-tcp-out', '--wf-udp-out', '--wf-tcp-empty',
        '--blob', '--filter-l7', '--filter-tcp', '--filter-udp',
        '--hostlist', '--hostlist-domains', '--hostlist-exclude',
        '--hostlist-exclude-domains', '--import', '--ipcache-hostname',
        '--ipcache-lifetime', '--in-range', '--ipset', '--ipset-exclude',
        '--lua-desync', '--lua-init', '--name', '--new', '--out-range',
        '--payload', '--template',
    }),
}

# Flowseal 2.0.0's default YouTube WS block (service.bat mode "ws-disorder",
# used when utils\youtube_ws.enabled does not exist). VORQELI never runs
# service.bat, so the safe default is expanded in-process.
_YOUTUBE_WS_OPTIONS = (
    '--wf-tcp-empty=1',
    '--ipcache-hostname=1',
    '--lua-init=@"..\\lua\\wssize-compensate.lua"',
    '--lua-init=@"..\\lua\\wssize-retry.lua"',
)
_YOUTUBE_WS_PROFILE = (
    '--name=GooglevideoWS',
    '--filter-tcp=443',
    '--hostlist-domains=googlevideo.com',
    '--payload=all',
    '--in-range=-s1',
    '--lua-desync=wssize_first_retry',
    '--lua-desync=wssize_compensate',
    '--in-range=x',
    '--lua-desync=wssize:wsize=1:scale=1',
    '--payload=tls_client_hello',
    '--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero',
    '--new',
)
# Inline --lua-init Lua snippets seen in official profiles. Only these exact
# literals are accepted; no arbitrary inline Lua is ever passed to winws2.
_INLINE_LUA_BLOBS = (
    '@"..\\lua\\wssize-compensate.lua"',
    '@"..\\lua\\wssize-retry.lua"',
)


def _parse_script(script: str) -> tuple[str, tuple[str, ...], list[str]]:
    """Read only the single official WinWS start declaration; never run BAT."""
    match = _SCRIPT.search(script)
    if not match or script[:match.start()].count('start "zapret:'):
        raise ValueError('Не найден официальный запуск WinWS в ALT-профиле')
    engine = match.group(1).lower()
    body = re.sub(r'\^\s*\r?\n', ' ', match.group(2)).strip()
    options: list[str] = []
    gaps: list[str] = []
    cursor = 0
    for token in _TOKEN.finditer(body):
        gap = body[cursor:token.start()].strip()
        gaps.append(gap)
        cursor = token.end()
        options.append(token.group())
    tail = body[cursor:].strip()
    gaps.append(tail)
    for gap in gaps:
        if gap and gap not in (_GAP_BEFORE, _GAP_PROFILE):
            # Catch any non-option token / injected extra command.
            raise ValueError('ALT-профиль содержит неподдерживаемый фрагмент')
    if not options or not options[0].startswith('--'):
        raise ValueError('ALT-профиль содержит неподдерживаемый фрагмент')
    first = options[0].split('=', 1)[0]
    if first not in ('--wf-tcp', '--wf-tcp-out'):
        raise ValueError('В ALT-профиле отсутствуют обязательные TCP-фильтры')
    return engine, tuple(options), gaps


def _source_options(script: str) -> tuple[str, ...]:
    return _parse_script(script)[1]


def detect_bundle_kind(root: Path) -> str:
    """Classify an extracted Flowseal bundle from its actual files."""
    exe2 = root / 'bin' / 'winws2.exe'
    lua = root / 'lua'
    if exe2.is_file() and lua.is_dir():
        return '2.0.0'
    return '1.10.4'


def _has_engine_gaps(gaps: list[str]) -> bool:
    return _GAP_BEFORE in gaps and _GAP_PROFILE in gaps


def build_alt_arguments(root: Path, mode: str, *, game_mode: str = 'disabled',
                        game_tcp_ports: str = '1024-65535',
                        game_udp_ports: str = '1024-65535',
                        ipset_override: Path | None = None) -> tuple[str, ...]:
    """Parse a trusted extracted profile to argv; never pass text through a shell.

    The official service.bat creates optional *-user.txt lists, game filter
    variables and the YouTube WS helper. Missing optional user lists are
    omitted, unexpanded game filters are omitted as whole --new groups, and the
    default YouTube WS block is expanded for 2.0.0. No unverified script runs.
    """
    version = detect_bundle_kind(root)
    table = PROFILE_TABLES[version]
    tcp_filter, udp_filter = game_ports(game_mode, game_tcp_ports, game_udp_ports)
    if mode in table['alt']:
        filename = alt_filename(mode, version)
    elif mode in table['extra']:
        filename = table['extra'][mode]
    else:
        raise ValueError('Неизвестный официальный профиль Flowseal')
    script_path = root / filename
    if script_path.is_symlink() or not script_path.is_file() or script_path.stat().st_size > 40_000:
        raise ValueError('ALT-файл Flowseal отсутствует либо недопустим')
    try:
        src = script_path.read_text(encoding='utf-8-sig')
    except UnicodeError as exc:
        raise ValueError('Неверная кодировка ALT-профиля') from exc
    engine, options, gaps = _parse_script(src)
    expected_engine = table['engine']
    if engine != expected_engine:
        raise ValueError('Исполняемый файл не соответствует профилю Flowseal')
    # Flowseal 2.0.0 profiles rely on service.bat placeholders for the YouTube
    # WS helper. VORQELI never runs it, so expand the safe defaults in-process.
    has_ws = _has_engine_gaps(gaps) and version == '2.0.0'
    if version == '2.0.0' and '%YoutubeWS' in src and not has_ws:
        raise ValueError('ALT-профиль содержит неподдерживаемый фрагмент')
    allowed = _ALLOWED_OPTIONS[version]
    groups: list[list[str]] = [[]]
    for index, entry in enumerate(options):
        gap = gaps[index] if index < len(gaps) else ''
        if gap == _GAP_BEFORE:
            groups[-1].extend(_YOUTUBE_WS_OPTIONS)
        elif gap == _GAP_PROFILE:
            groups.append(['__WS_PROFILE__'])
            groups.append([])
        if entry == '--new':
            groups.append([])
        else:
            groups[-1].append(entry)
    if gaps and gaps[-1] == _GAP_PROFILE:
        groups.append(['__WS_PROFILE__'])
    output: list[str] = []
    for group in groups:
        if not group:
            continue
        if group == ['__WS_PROFILE__']:
            group = list(_YOUTUBE_WS_PROFILE)
        if game_mode == 'disabled' and any(
            '--filter-tcp=%GameFilterTCP%' in entry or
            '--filter-udp=%GameFilterUDP%' in entry for entry in group
        ):
            continue
        converted = _convert_group(root, group, version, allowed, game_mode,
                                   tcp_filter, udp_filter, ipset_override)
        if not converted:
            continue
        if output:
            output.append('--new')
        output.extend(converted)
    if not output or '--wf-tcp' not in ''.join(output):
        raise ValueError('ALT-профиль не содержит правил перехвата')
    if len(output) > 320:
        raise ValueError('ALT-профиль слишком большой')
    return tuple(output)


def _convert_group(root: Path, group: list[str], version: str,
                   allowed: frozenset[str], game_mode: str,
                   tcp_filter: str, udp_filter: str,
                   ipset_override: Path | None):
    """Convert one --new group; return None when it must be skipped."""
    converted: list[str] = []
    for token in group:
        key = token.split('=', 1)[0].lower()
        if key not in allowed:
            raise ValueError('Неизвестная переменная или аргумент ALT-профиля')
        if token.startswith('--wf-') and game_mode == 'disabled':
            token = token.replace(',%GameFilterTCP%', '').replace(',%GameFilterUDP%', '')
        else:
            token = token.replace('%GameFilterTCP%', tcp_filter).replace(
                '%GameFilterUDP%', udp_filter)
        if token.startswith('--filter-') and _VARIABLE.search(token) and 'GameFilter' in token:
            raise ValueError('Неразрешённый игровой фильтр Flowseal')
        # Strip surrounding quotes on a value; the subprocess argv preserves
        # spaces without shell quoting.
        if '="' in token and token.endswith('"'):
            k, value = token.split('=', 1)
            token = f'{k}={value[1:-1]}'
        if '%LISTS%' in token or '%BIN%' in token:
            token = _resolve_resource(root, token, ipset_override)
            if token is None:
                # Missing service.bat-created *-user.txt list: omit that option.
                continue
        elif '%LUA%' in token or key == '--lua-init':
            token = _resolve_lua_init(root, token, key)
        if token is None:
            return None
        if '%' in token or not _OPTION.fullmatch(token):
            raise ValueError('Неизвестная переменная или аргумент ALT-профиля')
        converted.append(token)
    return converted


def _resolve_resource(root: Path, token: str, ipset_override: Path | None):
    if '=' not in token:
        raise ValueError('Недопустимая ссылка на файл Flowseal')
    key, value = token.split('=', 1)
    prefix = '%LISTS%' if value.startswith('%LISTS%') else (
        '%BIN%' if value.startswith('%BIN%') else None)
    if prefix is None:
        raise ValueError('Неизвестное размещение ресурса Flowseal')
    name = value[len(prefix):]
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+', name) or '..' in name:
        raise ValueError('Недопустимое имя ресурса Flowseal')
    base = root / ('lists' if prefix == '%LISTS%' else 'bin')
    path = base / name
    if not path.is_file() or path.is_symlink():
        if prefix == '%LISTS%' and name.endswith('-user.txt'):
            # Original service.bat creates these; omitted safely.
            return None
        raise ValueError('В официальном профиле не найден ресурс: ' + name)
    if prefix == '%LISTS%' and name == 'ipset-all.txt' and ipset_override is not None:
        if not ipset_override.is_file() or ipset_override.is_symlink():
            raise ValueError('Не найден безопасный IPSet фильтр VORQELI')
        path = ipset_override
    return key + '=' + str(path)


def _resolve_lua_init(root: Path, token: str, key: str):
    """Resolve --lua-init=@"%LUA%x.lua" / @"..\\lua\\x.lua" or known literal."""
    if key != '--lua-init':
        raise ValueError('Неизвестная переменная или аргумент ALT-профиля')
    if '=' not in token:
        raise ValueError('Недопустимая ссылка на файл Flowseal')
    k, value = token.split('=', 1)
    if value == 'zero256=string.rep(string.char(0),256)':
        # The only inline Lua literal in official profiles (service.bat-style
        # zero-blob helper); surrounding quotes were already stripped.
        return k + '=' + 'zero256=string.rep(string.char(0),256)'
    if not value.startswith('@"') or not value.endswith('"'):
        # Plain inline literal --lua-init="zero256=string.rep(string.char(0),256)"
        if value.startswith('"') and value.endswith('"'):
            literal = value[1:-1]
            if literal in _INLINE_LUA_BLOBS:
                return k + '=' + literal
            if literal == 'zero256=string.rep(string.char(0),256)' and 'string.char' in literal:
                # Only exact known literal is accepted.
                return k + '=' + literal
        raise ValueError('Недопустимая инициализация Lua в профиле Flowseal')
    raw = value[2:-1]
    lua_dir = root / 'lua'
    if raw.startswith('%LUA%'):
        name = raw[len('%LUA%'):]
    elif raw.startswith('..\\lua\\') or raw.startswith('../lua/'):
        name = raw.replace('/', '\\').split('\\', 2)[2]
    else:
        raise ValueError('Неизвестное размещение ресурса Flowseal')
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+', name) or '..' in name or not name.endswith('.lua'):
        raise ValueError('Недопустимое имя ресурса Flowseal')
    path = lua_dir / name
    if not path.is_file() or path.is_symlink():
        raise ValueError('В официальном профиле не найден ресурс: ' + name)
    # Official scripts are loaded relative to bin/ as @"..\lua\<name>".
    # VORQELI passes an absolute path so the child working directory cannot
    # redirect Lua loading.
    return k + '=@"' + str(path) + '"'
