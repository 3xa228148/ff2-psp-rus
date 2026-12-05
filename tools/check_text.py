#!/usr/bin/env python3
"""Проверка перевода: символы, служебные коды и ширина строк в пикселях.

    python3 tools/check_text.py ОБРАЗ.iso [ФАЙЛ.txt ...]

Без списка файлов проверяется вся папка translation/text. Для каждой записи
ширина самой длинной строки сравнивается с шириной оригинала (translation/limits.json,
создаётся tools/export_text.py) и с пределом окна. Служебные коды {cXX}/{kw:XXXX}
должны совпадать с оригиналом по составу.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from ff2lib import arcv, boot, font, image, sszl, text  # noqa: E402
from ff2lib import project as projmod  # noqa: E402
from ff2lib import console  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
DIALOG_MAX = 384        # ширина текста в окне диалога с портретом, px (шрифт 12a12)
DIALOG_LINES = 3        # строк на страницу


def widths_of(t, fnt, tbl):
    """Ширина каждой строки текста перевода (сообщения) в пикселях."""
    out = []
    for line in t.split('\n'):
        w = 0
        pos = 0
        for m in text._TAG.finditer(line):
            w += _plain_width(line[pos:m.start()], fnt, tbl)
            tok = m.group(0)
            if tok in ('{c02}', '{c03}', '{c04}', '{c05}', '{c06}'):
                w += 6 * fnt.width(0x8260)
            pos = m.end()
        w += _plain_width(line[pos:], fnt, tbl)
        out.append(w)
    return out


def _plain_width(s, fnt, tbl):
    w = 0
    for ch in s:
        code = text.CH2CODE.get(ch)
        if code is None:
            continue
        w += fnt.width(0x8140) if code == text.SPACE else fnt.width(tbl[code])
    return w


def boot_too_wide(w, ref, wide_box=False):
    """Строки BOOT.BIN: длинные строки окон не шире оригинала (+8 px; в широком
    нижнем окне настроек - до 400 px), короткие надписи списков - не больше
    чем в полтора раза шире."""
    if ref >= 150:
        return w > (max(ref + 8, 400) if wide_box else ref + 8)
    return w > max(ref * 1.5 + 12, 60)


def codes_of(t):
    return sorted(m.group(0) for m in text._TAG.finditer(t) if m.group(0) not in ('{{', '{end}'))


def main():
    console.setup()          # UTF-8 и при перенаправленном выводе (Windows)
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    iso = image.read_image(sys.argv[1])
    data = image.read_file(iso, projmod.DATA)
    ents = arcv.parse(data)
    pf = {k: (sszl.decompress(v) if v[:4] == b'SSZL' else v) for k, v in arcv.files(arcv.get(data, ents, 'font_pack_sac')).items()}
    f12 = font.Font(pf['font12a12'])
    f8 = font.Font(sszl.decompress(arcv.get(data, ents, 'font8x8')))
    bootbin = image.read_file(iso, projmod.BOOT)
    msg_tbl = boot.read_u16_table(bootbin, boot.TABLE_MSG[0], 0xB2)
    ascii_tbl = boot.read_u16_table(bootbin, boot.TABLE_ASCII, 256)
    # таблицы с кириллицей (как после сборки)
    bb = bytearray(bootbin)
    boot.patch_tables(bb, text.CYR_CODES, 0)
    msg_tbl = boot.read_u16_table(bb, boot.TABLE_MSG[0], 0xB2)
    # кириллические глифы: ширины из файлов проекта
    proj = projmod.Project(os.path.join(ROOT, 'translation'))
    for fname, fnt in (('font12a12', f12), ('font8x8', f8)):
        up = dict(zip(text.CYR_UPPER, boot.CYR_SJIS_UPPER))
        lo = dict(zip(text.CYR_LOWER, boot.CYR_SJIS_LOWER))
        for ch, g in proj.glyphs.get(fname, {}).items():
            fnt.put(up.get(ch) or lo.get(ch), g)
    limits = {}
    lp = os.path.join(ROOT, 'translation', 'limits.json')
    if os.path.exists(lp):
        with open(lp, encoding='utf-8') as f:
            limits = json.load(f)
    # оригинальные тексты (для сравнения кодов)
    dictionary = text.parse_dict(pf['mesdata_US_gat'])
    orig = [text.decode(text.expand(m, dictionary)) for m in text.parse_messages(pf['mesdata_US_ein'], pf['mesdata_US_wbl'])]
    recs = {r.ptr_off: r for r in boot.find_records(bootbin)}

    files = []
    for arg in sys.argv[2:] or [os.path.join(ROOT, 'translation', 'text')]:
        if os.path.isdir(arg):
            for dp, _, fns in os.walk(arg):
                files += [os.path.join(dp, fn) for fn in sorted(fns) if fn.endswith('.txt')]
        else:
            files.append(arg)
    problems = 0
    for path in files:
        rel = os.path.relpath(path, ROOT)
        fn = os.path.basename(path)
        if fn == 'psp_messages.txt':
            continue
        items = projmod.read_keyed(path)
        for key, t in items.items():
            if fn.startswith('boot_') and key[:2] in ('s:', 'u:'):
                off = int(key[2:], 16)
                if off >= len(bootbin) or (bootbin[off - 1] != 0 and off % 4):
                    print('%s [%s]: по этому адресу нет строки' % (rel, key))
                    problems += 1
                    continue
                if key[0] == 's':
                    try:
                        boot.encode_string(t)
                    except ValueError as e:
                        print('%s [%s]: %s' % (rel, key, e))
                        problems += 1
                        continue
                    w = max(sum(f8.width(ascii_tbl[c] if c < 0x80 else c) for c in boot.string_codes(line)) for line in t.split('\n'))
                    ref = limits.get('boot', {}).get(key)
                    if ref is not None and boot_too_wide(w, ref, fn in ('boot_options.txt', 'boot_config.txt')):
                        print('%s [%s]: ширина %d px, оригинал %d px: %r' % (rel, key, w, ref, t))
                        problems += 1
                continue
            if fn.startswith('boot_'):
                addr = int(key, 16)
                r = recs.get(addr)
                if r is None:
                    print('%s [%s]: нет такой записи в BOOT.BIN' % (rel, key))
                    problems += 1
                    continue
                try:
                    boot.encode_string(t)
                except ValueError as e:
                    print('%s [%s]: %s' % (rel, key, e))
                    problems += 1
                    continue
                w = max(sum(f8.width(ascii_tbl[c] if c < 0x80 else c) for c in boot.string_codes(line)) for line in t.split('\n'))
                ref = limits.get('boot', {}).get(key)
                if ref is not None and boot_too_wide(w, ref, fn in ('boot_options.txt', 'boot_config.txt')):
                    print('%s [%s]: ширина %d px, оригинал %d px: %r' % (rel, key, w, ref, t))
                    problems += 1
                if t.count('\n') != r.strs[0].count(b'\n'):
                    print('%s [%s]: число строк %d, в оригинале %d' % (rel, key, t.count('\n') + 1, r.strs[0].count(b'\n') + 1))
                    problems += 1
            else:
                n = int(key)
                try:
                    text.encode(t)
                except text.TextError as e:
                    print('%s [%s]: %s' % (rel, key, e))
                    problems += 1
                    continue
                if n < len(orig) and codes_of(t) != codes_of(orig[n]):
                    print('%s [%s]: служебные коды %s, в оригинале %s' % (rel, key, ' '.join(codes_of(t)), ' '.join(codes_of(orig[n]))))
                    problems += 1
                ws = widths_of(t, f12, msg_tbl)
                ref = limits.get('messages', {}).get(key, 0)
                limit = max(ref, DIALOG_MAX)
                if max(ws) > limit:
                    print('%s [%s]: строка %d px (предел %d): %r' % (rel, key, max(ws), limit, t.split('\n')[ws.index(max(ws))]))
                    problems += 1
                if n < len(orig):
                    on = orig[n].count('\n')
                    if 783 <= n < 1919 or 2500 <= n < 2978:
                        # диалоги: страницы по 3 строки, число страниц не больше оригинала
                        if (t.count('\n') // DIALOG_LINES) > (on // DIALOG_LINES):
                            print('%s [%s]: страниц больше, чем в оригинале (%d строк против %d)' % (rel, key, t.count('\n') + 1, on + 1))
                            problems += 1
                    elif 472 <= n <= 703:
                        # названия мест: окно вмещает две строки независимо от оригинала
                        if t.count('\n') > 1:
                            print('%s [%s]: название места длиннее двух строк' % (rel, key))
                            problems += 1
                    elif t.count('\n') != on:
                        print('%s [%s]: число строк %d, в оригинале %d' % (rel, key, t.count('\n') + 1, on + 1))
                        problems += 1
    print('Проблем: %d' % problems)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
