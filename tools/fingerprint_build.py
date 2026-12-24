#!/usr/bin/env python3
"""Fingerprint a retail or demo Men in Black: The Game (1997) PC build.

Inspects MiB.exe / MIBDEMO.EXE plus any companion RenderWare 2.1 DLLs
(RWL21.DLL, RWDL*.DLL) inside --game-dir (or a single executable via --exe),
checks against data/known-builds.json, and optionally emits a clean JSON entry
ready to contribute a newly discovered regional build (US English SouthPeak,
UK English Gremlin, DE, FR, RU, or MIBDEMO).

Examples:
    python3 tools/fingerprint_build.py --game-dir ./game
    python3 tools/fingerprint_build.py --exe ./game/MiB.exe --show-strings
    python3 tools/fingerprint_build.py --game-dir ./game --emit-known-build
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_KNOWN = os.path.join(ROOT, 'data', 'known-builds.json')

EXE_CANDIDATES = ('MiB.exe', 'MIBDEMO.EXE')
COMPANION_DLLS = (
    'RWL21.DLL',
    'RWDL8D21.DLL',
    'RWDL8B21.DLL',
    'RWDL6D21.DLL',
    'RWDL6B21.DLL',
    'RWDLMD21.DLL',
    'RWDLMB21.DLL',
    'RWDL6DHW.DLL',
)

DLL_ROLES = {
    'RWL21.DLL': 'Core RenderWare 2.1 runtime library',
    'RWDL8D21.DLL': '8-bit DirectDraw software rasterizer',
    'RWDL8B21.DLL': '8-bit GDI/DIB software rasterizer',
    'RWDL6D21.DLL': '16-bit DirectDraw software rasterizer',
    'RWDL6B21.DLL': '16-bit GDI/DIB software rasterizer',
    'RWDLMD21.DLL': 'MMX DirectDraw software rasterizer',
    'RWDLMB21.DLL': 'MMX GDI/DIB software rasterizer',
    'RWDL6DHW.DLL': 'Legacy S3 ViRGE hardware rasterizer (S3DTKW.dll)',
}

LCID_NAMES = {
    0x0407: 'de-DE (German)',
    0x0409: 'en-US (English)',
    0x040C: 'fr-FR (French)',
    0x0410: 'it-IT (Italian)',
    0x0419: 'ru-RU (Russian)',
    0x0809: 'en-GB (English UK)',
    0x0C0A: 'es-ES (Spanish)',
}

INSTALLSHIELD_LIDS = {
    '0007': ('de', 'German'),
    '0009': ('en', 'English'),
    '000a': ('es', 'Spanish'),
    '000c': ('fr', 'French'),
    '0010': ('it', 'Italian'),
    '0019': ('ru', 'Russian'),
}


def hash_file(path):
    md5 = hashlib.md5()
    sha1 = hashlib.sha1()
    sha256 = hashlib.sha256()
    size = 0
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            size += len(chunk)
            md5.update(chunk)
            sha1.update(chunk)
            sha256.update(chunk)
    return {
        'size': size,
        'md5': md5.hexdigest(),
        'sha1': sha1.hexdigest(),
        'sha256': sha256.hexdigest(),
    }


def find_in_dir_ci(directory, filename):
    if not directory or not os.path.isdir(directory):
        return None
    want = filename.lower()
    for entry in sorted(os.listdir(directory)):
        if entry.lower() == want:
            full = os.path.join(directory, entry)
            if os.path.isfile(full):
                return full
    return None


def locate_in_game_dir(game_dir, filename):
    hit = find_in_dir_ci(game_dir, filename)
    if hit:
        return hit
    if game_dir and os.path.isdir(game_dir):
        for entry in sorted(os.listdir(game_dir)):
            if entry.lower() in ('program dlls', 'shared dlls'):
                sub = os.path.join(game_dir, entry)
                hit = find_in_dir_ci(sub, filename)
                if hit:
                    return hit
    return None


def locate_main_exe(game_dir, exe_override=None):
    if exe_override:
        return exe_override if os.path.isfile(exe_override) else None
    for cand in EXE_CANDIDATES:
        hit = find_in_dir_ci(game_dir, cand)
        if hit:
            return hit
    return None


def format_pe_timestamp(ts):
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_version_info(pe):
    out = {'strings': {}, 'fixed_file_version': None, 'fixed_product_version': None}
    if hasattr(pe, 'VS_FIXEDFILEINFO') and pe.VS_FIXEDFILEINFO:
        ffi = pe.VS_FIXEDFILEINFO[0]
        out['fixed_file_version'] = '%d.%d.%d.%d' % (
            ffi.FileVersionMS >> 16, ffi.FileVersionMS & 0xFFFF,
            ffi.FileVersionLS >> 16, ffi.FileVersionLS & 0xFFFF,
        )
        out['fixed_product_version'] = '%d.%d.%d.%d' % (
            ffi.ProductVersionMS >> 16, ffi.ProductVersionMS & 0xFFFF,
            ffi.ProductVersionLS >> 16, ffi.ProductVersionLS & 0xFFFF,
        )
    if hasattr(pe, 'FileInfo'):
        for fi in pe.FileInfo:
            for entry in fi:
                if hasattr(entry, 'StringTable'):
                    for st in entry.StringTable:
                        for k, v in st.entries.items():
                            ks = k.decode('utf-8', 'replace')
                            vs = v.decode('utf-8', 'replace')
                            out['strings'].setdefault(ks, vs)
    return out


def parse_rt_strings(pe):
    by_lang = {}
    if not hasattr(pe, 'DIRECTORY_ENTRY_RESOURCE'):
        return by_lang
    for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if entry.id != 6:  # RT_STRING
            continue
        for id_entry in entry.directory.entries:
            block_id = id_entry.id
            for lang_entry in id_entry.directory.entries:
                lcid = lang_entry.id
                rva = lang_entry.data.struct.OffsetToData
                size = lang_entry.data.struct.Size
                raw = pe.get_data(rva, size)
                off = 0
                for idx in range(16):
                    if off + 2 > len(raw):
                        break
                    slen = struct.unpack_from('<H', raw, off)[0]
                    off += 2
                    if slen:
                        text = raw[off:off + slen * 2].decode('utf-16-le', 'replace')
                        off += slen * 2
                        by_lang.setdefault(lcid, {})[(block_id - 1) * 16 + idx] = text
    return by_lang


def inspect_pe(path):
    import pefile

    hashes = hash_file(path)
    pe = pefile.PE(path, fast_load=False)
    oh = pe.OPTIONAL_HEADER
    fh = pe.FILE_HEADER
    base = oh.ImageBase
    ep = base + oh.AddressOfEntryPoint
    ts = fh.TimeDateStamp

    code_sec = None
    for s in pe.sections:
        if s.Characteristics & 0x20000000:
            code_sec = s
            break
    code_start = base + code_sec.VirtualAddress if code_sec else base
    code_end = base + code_sec.VirtualAddress + code_sec.SizeOfRawData if code_sec else base

    has_reloc = bool(getattr(pe, 'DIRECTORY_ENTRY_BASERELOC', None))
    has_debug = bool(getattr(pe, 'DIRECTORY_ENTRY_DEBUG', None))
    imports = {}
    rwl_ordinals = 0
    if hasattr(pe, 'DIRECTORY_ENTRY_IMPORT'):
        for d in pe.DIRECTORY_ENTRY_IMPORT:
            dll = d.dll.decode('ascii', 'replace')
            imports[dll] = len(d.imports)
            if dll.lower() == 'rwl21.dll':
                rwl_ordinals = sum(1 for imp in d.imports if imp.import_by_ordinal)

    exports_count = 0
    if hasattr(pe, 'DIRECTORY_ENTRY_EXPORT') and pe.DIRECTORY_ENTRY_EXPORT:
        exports_count = len(pe.DIRECTORY_ENTRY_EXPORT.symbols)

    ver = parse_version_info(pe)
    rt_strings = parse_rt_strings(pe)

    raw_bytes = open(path, 'rb').read()
    has_rtti = b'.?AV' in raw_bytes or b'.?AU' in raw_bytes
    has_mibdemo_str = b'MIBDEMO' in raw_bytes
    crt = 'dynamic MSVCRT' if any(d.lower().startswith('msvcrt') for d in imports) else 'static LIBCMT'
    linker = '%d.%02d' % (oh.MajorLinkerVersion, oh.MinorLinkerVersion)

    # Detect publisher markers from RT_STRING #34 and raw executable strings
    en_strings = rt_strings.get(0x0409) or (next(iter(rt_strings.values())) if rt_strings else {})
    support_msg = en_strings.get(34, '')
    publisher_markers = []
    if re.search(r'gremlin', support_msg, re.I) or b'Gremlin' in raw_bytes:
        publisher_markers.append('Gremlin Interactive')
    if re.search(r'southpeak', support_msg, re.I) or re.search(rb'southpeak', raw_bytes, re.I):
        publisher_markers.append('SouthPeak Interactive')
    if os.path.basename(path).lower() == 'mibdemo.exe':
        publisher_markers.append('MIBDEMO executable basename')

    pe.close()
    return {
        'file': os.path.basename(path),
        **hashes,
        'pe_timestamp': format_pe_timestamp(ts),
        'pe_timestamp_raw': '0x%08X' % ts,
        'linker': linker,
        'compiler_summary': 'MSVC %s (%s, %s, %s%s)' % (
            linker,
            crt,
            'RTTI' if has_rtti else 'no RTTI',
            'intact .reloc' if has_reloc else 'stripped .reloc',
            ', debug dir present' if has_debug else '',
        ),
        'image_base': '0x%08X' % base,
        'entry_point': '0x%08X' % ep,
        'code_start': '0x%08X' % code_start,
        'code_end': '0x%08X' % code_end,
        'has_reloc': has_reloc,
        'has_debug_dir': has_debug,
        'has_mibdemo_support': has_mibdemo_str,
        'import_dlls': imports,
        'rwl21_ordinal_imports': rwl_ordinals,
        'exports_count': exports_count,
        'version_info': ver,
        'rt_string_lcids': ['0x%04X' % k for k in sorted(rt_strings)],
        'rt_string_counts': {'0x%04X' % k: len(v) for k, v in sorted(rt_strings.items())},
        'rt_strings': rt_strings,
        'publisher_markers': publisher_markers,
        'support_string_34': support_msg,
        'easter_egg_string_46': en_strings.get(46, ''),
    }


def inspect_game_dir_markers(game_dir):
    markers = {}
    if not game_dir or not os.path.isdir(game_dir):
        return markers

    tag_path = find_in_dir_ci(game_dir, 'DATA.TAG')
    if tag_path:
        tag = {}
        for line in open(tag_path, encoding='latin-1', errors='replace'):
            if '=' in line:
                k, v = line.split('=', 1)
                tag[k.strip()] = v.strip()
        markers['data_tag'] = tag

    lid_path = find_in_dir_ci(game_dir, 'setup.lid')
    if lid_path:
        txt = open(lid_path, encoding='latin-1', errors='replace').read()
        m = re.search(r'key0\s*=\s*([0-9a-fA-F]{4})', txt, re.I)
        if m:
            lid = m.group(1).lower()
            markers['installshield_lid'] = lid
            if lid in INSTALLSHIELD_LIDS:
                markers['installshield_language'] = INSTALLSHIELD_LIDS[lid][1]

    if find_in_dir_ci(game_dir, 'Gremlin on the web.URL'):
        markers['gremlin_url_present'] = True

    readme = find_in_dir_ci(game_dir, 'README.TXT')
    if readme:
        rtxt = open(readme, encoding='latin-1', errors='replace').read(4096)
        if re.search(r'southpeak', rtxt, re.I):
            markers['readme_publisher'] = 'SouthPeak Interactive'
        elif re.search(r'gremlin', rtxt, re.I):
            markers['readme_publisher'] = 'Gremlin Interactive'

    mib_bin = find_in_dir_ci(game_dir, 'MIB.bin')
    if mib_bin:
        hdr = open(mib_bin, 'rb').read(64)
        m = re.search(rb'v\d+\.\d+\.\d+', hdr)
        if m:
            markers['mib_bin_version'] = m.group(0).decode('ascii')

    markers['has_movies_dir'] = bool(
        any(e.lower() == 'movies' and os.path.isdir(os.path.join(game_dir, e)) for e in os.listdir(game_dir))
    )
    return markers


def build_known_builds_snippet(exe_info, dll_infos, dir_markers):
    ver_str = exe_info['version_info']['strings'].get('FileVersion', '1.00')
    pubs = list(exe_info['publisher_markers'])
    if dir_markers.get('data_tag', {}).get('Company'):
        pubs.insert(0, dir_markers['data_tag']['Company'])
    elif dir_markers.get('readme_publisher'):
        pubs.insert(0, dir_markers['readme_publisher'])
    publisher = pubs[0] if pubs else 'Unknown Publisher'

    is_demo = exe_info['file'].lower() == 'mibdemo.exe'
    lid = dir_markers.get('installshield_lid')
    lang_code = INSTALLSHIELD_LIDS.get(lid, ('en', 'English'))[0] if lid else 'xx'
    name = ('demo-%s-%s' if is_demo else 'retail-%s-%s') % (lang_code, ver_str)

    entry = {
        'name': name,
        'title': 'Men in Black: The Game',
        'edition': '%s (%s)' % (
            'Playable Demo' if is_demo else ('%s PC CD-ROM' % dir_markers.get('installshield_language', 'Regional')),
            publisher,
        ),
        'publisher': publisher,
        'developer': exe_info['version_info']['strings'].get('CompanyName', 'Gigawatt Studios'),
        'version': ver_str,
        'file': exe_info['file'],
        'size': exe_info['size'],
        'md5': exe_info['md5'],
        'sha1': exe_info['sha1'],
        'pe_timestamp': exe_info['pe_timestamp'],
        'pe_timestamp_raw': exe_info['pe_timestamp_raw'],
        'compiler': exe_info['compiler_summary'],
        'image_base': exe_info['image_base'],
        'entry_point': exe_info['entry_point'],
        'code_start': exe_info['code_start'],
        'code_end': exe_info['code_end'],
        'rt_string_lcids': exe_info['rt_string_lcids'],
        'rt_string_count': max(exe_info['rt_string_counts'].values(), default=0),
        'companion_dlls': {},
    }
    if exe_info['version_info'].get('fixed_file_version'):
        entry['file_version_fixed'] = exe_info['version_info']['fixed_file_version']
    if dir_markers.get('data_tag', {}).get('Misc'):
        entry['sku'] = dir_markers['data_tag']['Misc']
    if lid:
        entry['installshield_lid'] = lid

    for dll_name, info in dll_infos.items():
        rw_ver = info['version_info']['strings'].get('FileVersion', '')
        d_entry = {
            'sha256': info['sha256'],
            'size': info['size'],
            'pe_timestamp': info['pe_timestamp'],
            'image_base': info['image_base'],
            'entry_point': info['entry_point'],
        }
        if rw_ver:
            d_entry['rw_version'] = rw_ver
        if dll_name in DLL_ROLES:
            d_entry['role'] = DLL_ROLES[dll_name]
        entry['companion_dlls'][dll_name] = d_entry

    return {exe_info['sha256']: entry}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game-dir', default=None,
                    help='game install or disc directory (default: $MIB_GAME_DIR, dirname(--exe), or ./game)')
    ap.add_argument('--exe', default=None, help='path to MiB.exe or MIBDEMO.EXE')
    ap.add_argument('--known-builds', default=DEFAULT_KNOWN,
                    help='path to known-builds.json (default: data/known-builds.json)')
    ap.add_argument('--json', action='store_true', help='print full fingerprint report as JSON')
    ap.add_argument('--emit-known-build', action='store_true',
                    help='print only a ready-to-contribute data/known-builds.json JSON snippet')
    ap.add_argument('--show-strings', action='store_true',
                    help='print localized RT_STRING entries that vary across embedded LCIDs')
    a = ap.parse_args(argv)

    if a.game_dir:
        game_dir = os.path.abspath(a.game_dir)
    elif a.exe:
        game_dir = os.path.dirname(os.path.abspath(a.exe))
    else:
        game_dir = os.path.abspath(os.environ.get('MIB_GAME_DIR', os.path.join(ROOT, 'game')))

    exe_path = locate_main_exe(game_dir, exe_override=a.exe)
    if not exe_path:
        sys.exit('no MiB.exe or MIBDEMO.EXE found in %s' % game_dir)

    exe_info = inspect_pe(exe_path)
    dll_infos = {}
    for dll_name in COMPANION_DLLS:
        p = locate_in_game_dir(game_dir, dll_name)
        if p:
            dll_infos[dll_name] = inspect_pe(p)

    dir_markers = inspect_game_dir_markers(game_dir)
    known = {}
    if a.known_builds and os.path.isfile(a.known_builds):
        known = json.load(open(a.known_builds, encoding='utf-8'))
    matched = known.get(exe_info['sha256'])
    snippet = build_known_builds_snippet(exe_info, dll_infos, dir_markers)

    if a.emit_known_build:
        print(json.dumps(snippet, indent=2))
        return 0

    if a.json:
        report = {
            'matched_build': matched['name'] if matched else None,
            'executable': {k: v for k, v in exe_info.items() if k != 'rt_strings'},
            'companion_dlls': {
                k: {dk: dv for dk, dv in v.items() if dk != 'rt_strings'}
                for k, v in dll_infos.items()
            },
            'directory_markers': dir_markers,
            'known_builds_snippet': snippet,
        }
        print(json.dumps(report, indent=2))
        return 0

    print('=== Men in Black: The Game — Build Fingerprint ===')
    print('Executable : %s (%s bytes)' % (exe_info['file'], format(exe_info['size'], ',')))
    print('SHA-256    : %s' % exe_info['sha256'])
    print('SHA-1 / MD5: %s / %s' % (exe_info['sha1'], exe_info['md5']))
    print('PE Stamp   : %s (%s)' % (exe_info['pe_timestamp'], exe_info['pe_timestamp_raw']))
    print('Compiler   : %s' % exe_info['compiler_summary'])
    print('Layout     : ImageBase %s, EntryPoint %s, .text %s..%s' % (
        exe_info['image_base'], exe_info['entry_point'], exe_info['code_start'], exe_info['code_end']))
    print('Imports    : %d DLLs (%d total), RWL21.DLL ordinals: %d' % (
        len(exe_info['import_dlls']), sum(exe_info['import_dlls'].values()), exe_info['rwl21_ordinal_imports']))

    ver = exe_info['version_info']
    if ver['fixed_file_version'] or ver['strings']:
        print('Version    : FileVersion=%s (fixed %s), Product=%s, Company=%s' % (
            ver['strings'].get('FileVersion', '?'),
            ver['fixed_file_version'] or '?',
            ver['strings'].get('ProductName', '?'),
            ver['strings'].get('CompanyName', '?'),
        ))
        if ver['strings'].get('Comments'):
            print('Comments   : %s' % ver['strings']['Comments'])

    lcid_summary = ', '.join(
        '%s %s (%d)' % (k, LCID_NAMES.get(int(k, 16), 'unknown'), exe_info['rt_string_counts'][k])
        for k in exe_info['rt_string_lcids']
    )
    print('RT_STRING  : %s' % (lcid_summary or 'none'))
    print('Markers    : %s%s' % (
        ', '.join(exe_info['publisher_markers']) or 'none in EXE',
        (' | MIBDEMO self-detect supported' if exe_info['has_mibdemo_support'] else ''),
    ))
    if dir_markers:
        extras = []
        if dir_markers.get('data_tag'):
            dt = dir_markers['data_tag']
            extras.append('DATA.TAG Company=%s Misc=%s' % (dt.get('Company', '?'), dt.get('Misc', '?')))
        if dir_markers.get('installshield_lid'):
            extras.append('setup.lid=%s (%s)' % (
                dir_markers['installshield_lid'], dir_markers.get('installshield_language', '?')))
        if dir_markers.get('mib_bin_version'):
            extras.append('MIB.bin=%s' % dir_markers['mib_bin_version'])
        if extras:
            print('Dir Meta   : %s' % ' | '.join(extras))

    print('\nCompanion RenderWare DLLs (%d found):' % len(dll_infos))
    for dll_name, info in dll_infos.items():
        rw_ver = info['version_info']['strings'].get('FileVersion', '?')
        status = ''
        if matched and dll_name in matched.get('companion_dlls', {}):
            want = matched['companion_dlls'][dll_name]['sha256']
            status = ' [MATCH]' if info['sha256'] == want else ' [DIFFERS from %s]' % matched['name']
        print('  %-13s %7s B  %-10s  %s  %s%s' % (
            dll_name, format(info['size'], ','), rw_ver, info['pe_timestamp'], info['sha256'][:16], status))

    if a.show_strings and exe_info['rt_strings']:
        by_lang = exe_info['rt_strings']
        all_ids = sorted({sid for d in by_lang.values() for sid in d})
        print('\nLocalized RT_STRING differences across LCIDs:')
        for sid in all_ids:
            vals = {lc: by_lang[lc].get(sid) for lc in sorted(by_lang)}
            if len(set(vals.values())) > 1:
                print('  ID %2d:' % sid)
                for lc, v in vals.items():
                    print('    0x%04X: %r' % (lc, v))

    print('')
    if matched:
        print('Registry   : MATCHED known build "%s" (%s)' % (matched['name'], matched.get('edition', '')))
    else:
        print('Registry   : UNKNOWN build (not in data/known-builds.json)')
        print('             Lift now with: python3 run_lift.py --game-dir <dir> --any-build')
        print('             Contribute snippet below (or run with --emit-known-build):')
        print(json.dumps(snippet, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
