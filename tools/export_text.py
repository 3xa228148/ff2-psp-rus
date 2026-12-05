#!/usr/bin/env python3
"""Выгрузить тексты игры из образа в текстовые файлы (для переводчиков).

    python3 tools/export_text.py ОБРАЗ.iso ПАПКА

Создаёт ПАПКА/text/... в том же формате, что и translation/text/, но с
английским текстом, а также ПАПКА/limits.json с шириной строк оригинала
в пикселях (для проверки перевода).
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from ff2lib import arcv, boot, font, image, sszl, text  # noqa: E402
from ff2lib import console  # noqa: E402

DATA = '/PSP_GAME/USRDIR/data/ff2_data.bin'
BOOT = '/PSP_GAME/SYSDIR/BOOT.BIN'

# диапазоны сообщений: (первое, последнее+1, файл, описание)
MSG_FILES = [
    (0, 121, 'battle/messages.txt', 'сообщения боя и показатели'),
    (121, 272, 'battle/items_skills.txt', 'предметы в бою и приёмы врагов (римские цифры - уровень, не переводить)'),
    (272, 403, 'battle/misc.txt', 'прочие сообщения боя'),
    (403, 425, 'menus/shop.txt', 'магазин'),
    (425, 472, 'menus/keyterms.txt', 'ключевые слова (термины)'),
    (472, 704, 'menus/places.txt', 'названия локаций (окно сохранения, карта)'),
    (704, 783, 'menus/keyterms2.txt', 'ключевые слова (список "Спросить/Выучить") и прочее'),
    (783, 1000, 'dialogs/story_01.txt', 'сюжетные сцены 1'),
    (1000, 1200, 'dialogs/npc_01.txt', 'жители и сцены 2'),
    (1200, 1400, 'dialogs/npc_02.txt', 'жители и сцены 3'),
    (1400, 1600, 'dialogs/npc_03.txt', 'жители и сцены 4'),
    (1600, 1800, 'dialogs/npc_04.txt', 'жители и сцены 5'),
    (1800, 1919, 'dialogs/npc_05.txt', 'жители и сцены 6, обучение'),
    (1919, 2111, 'battle/names.txt', 'состояния и названия приёмов'),
    (2111, 2300, 'menus/descriptions_items.txt', 'описания предметов, оружия и брони'),
    (2300, 2500, 'menus/descriptions_magic.txt', 'описания магии и ключевых слов, подсказки'),
    (2500, 2700, 'dialogs/extra_01.txt', 'дополнительные сцены 1'),
    (2700, 2901, 'dialogs/extra_02.txt', 'дополнительные сцены 2, титры'),
    (2901, 2978, 'dialogs/extra_03.txt', 'Тайный лабиринт, настройки окна'),
]

BOOT_FILES = {
    'menus/boot_menu.txt': 'меню, заголовки, подсказки интерфейса',
    'menus/boot_items.txt': 'предметы, оружие, броня, магия (списки инвентаря)',
    'menus/boot_monsters.txt': 'монстры (бестиарий, бой)',
    'menus/boot_keyterms.txt': 'ключевые слова и их описания',
    'menus/boot_config.txt': 'настройки, выбор языка, сохранение',
    'menus/boot_music.txt': 'музыкальный проигрыватель и галерея',
    'menus/boot_story.txt': 'вступление и эпилог (текст на экране)',
}


def boot_category(rec, en):
    o = rec.ptr_off
    if 0x282b00 <= o < 0x2861a4:
        return 'menus/boot_items.txt'
    if 0x289200 <= o < 0x28bcfc:
        return 'menus/boot_monsters.txt'
    if 0x2861a4 <= o < 0x289200:
        if 0x2868c8 <= o < 0x286e90 or 0x28736c <= o < 0x289200:
            return 'menus/boot_keyterms.txt'
        return 'menus/boot_config.txt'
    if 0x28d278 <= o < 0x28d8a0:
        return 'menus/boot_config.txt'
    if 0x28dcc8 <= o < 0x28e924:
        return 'menus/boot_story.txt'
    if 0x2cce7c <= o < 0x2cd600 or 0x28bcfc <= o < 0x28d278:
        return 'menus/boot_music.txt'
    return 'menus/boot_menu.txt'


def main():
    console.setup()          # UTF-8 и при перенаправленном выводе (Windows)
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    iso = image.read_image(sys.argv[1])
    out = os.path.abspath(sys.argv[2])
    data = image.read_file(iso, DATA)
    ents = arcv.parse(data)
    pack = arcv.get(data, ents, 'font_pack_sac')
    pf = {k: (sszl.decompress(v) if v[:4] == b'SSZL' else v) for k, v in arcv.files(pack).items()}
    ein, gat, wbl = pf['mesdata_US_ein'], pf['mesdata_US_gat'], pf['mesdata_US_wbl']
    dictionary = text.parse_dict(gat)
    msgs = [text.expand(m, dictionary) for m in text.parse_messages(ein, wbl)]
    f12 = font.Font(pf['font12a12'])
    f8 = font.Font(sszl.decompress(arcv.get(data, ents, 'font8x8')))
    bootbin = image.read_file(iso, BOOT)
    msg_tbl = boot.read_u16_table(bootbin, boot.TABLE_MSG[0], 0xB2)
    ascii_tbl = boot.read_u16_table(bootbin, boot.TABLE_ASCII, 256)

    def msg_widths(m, fnt):
        ws, cur = [], 0
        for kind, v in text.tokens(m):
            if kind == 'ctl' and v in (text.NEWLINE, text.END):
                ws.append(cur)
                cur = 0
            elif kind == 'ctl' and v == text.SPACE:
                cur += fnt.width(0x8140)
            elif kind == 'ch':
                cur += fnt.width(msg_tbl[v])
            elif kind == 'ctl' and v in (0xC2, 0xC3, 0xC4, 0xC5, 0xC6):
                cur += 6 * fnt.width(0x8260)      # имя героя, до 6 букв
        if cur:
            ws.append(cur)
        return ws

    limits = {'messages': {}, 'boot': {}}
    for first, last, rel, title in MSG_FILES:
        items = [text.decode(m) for m in msgs[first:last]]
        for k, m in enumerate(msgs[first:last]):
            limits['messages'][str(first + k)] = max(msg_widths(m, f12) or [0])
        comments = ['Final Fantasy II (PSP) - русский перевод. Раздел: %s.' % title,
                    'Сообщения %d-%d файла mesdata_US. Номера записей менять нельзя.' % (first, last - 1),
                    'Перенос строки - обычный перенос; в диалогах 3 строки на страницу, страницы идут подряд.',
                    '{cXX} - служебные коды игры, {kw:XXXX} - ключевое слово. Не удаляйте и не переставляйте их.',
                    '{cc2} {cc3} {cc4} - имена Фириона, Марии, Гая; {cc6} - четвёртый участник отряда.',
                    'Ширина строки проверяется программой tools/check_text.py.']
        text.write_text_file(os.path.join(out, 'text', rel), items, comments, first)

    recs = boot.find_records(bootbin)
    groups = {}
    for r in recs:
        en = r.strs[0].decode('latin1')
        if not en.strip():
            continue
        groups.setdefault(boot_category(r, en), []).append(r)
    for rel, rs in groups.items():
        lines = ['# Final Fantasy II (PSP) - русский перевод. Раздел: %s.' % BOOT_FILES.get(rel, rel),
                 '# Строки из BOOT.BIN. Ключ записи - адрес строки, менять нельзя.',
                 '# Перенос строки - обычный перенос. Ширина проверяется tools/check_text.py.', '']
        for r in rs:
            key = '%06x' % r.ptr_off
            en = r.strs[0].decode('latin1')
            lines.append('=== %s ===' % key)
            lines.append(en)
            limits['boot'][key] = max(sum(f8.width(ascii_tbl[c]) for c in line.encode('latin1')) for line in en.split('\n'))
        p = os.path.join(out, 'text', rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines) + '\n')

    # одиночные строки настроек (по указателям, вне троек)
    free = boot.find_free_strings(bootbin)
    lines = ['# Final Fantasy II (PSP) - русский перевод. Раздел: настройки (одиночные строки программы).',
             '# Ключ s:адрес - строка BOOT.BIN, на которую ссылаются указатели. Менять нельзя.',
             '# <BTN_IMG_CIRCLE> и <BTN_IMG_CROSS> - значки кнопок, оставить как есть.', '']
    for off in sorted(free):
        en = free[off].decode('latin1')
        lines += ['=== s:%06x ===' % off, en]
        limits['boot']['s:%06x' % off] = max(sum(f8.width(ascii_tbl[c]) for c in line.encode('latin1')) for line in en.split('\n'))
    p = os.path.join(out, 'text', 'menus', 'boot_options.txt')
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')

    # системные сообщения PSP (UTF-8)
    wxt = {e.name: data[e.offset:e.offset + e.size] for e in ents if e.name.endswith('_US_wxt')}
    lines = ['# Системные сообщения PSP (сохранение, загрузка). Выводятся системным шрифтом, любые символы.', '']
    for name in sorted(wxt):
        lines += ['=== %s ===' % name, wxt[name].rstrip(b'\0').decode('utf-8').replace('\r\n', '\n')]
    p = os.path.join(out, 'text', 'system', 'psp_messages.txt')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    with open(os.path.join(out, 'limits.json'), 'w', encoding='utf-8') as f:
        json.dump(limits, f, ensure_ascii=False, indent=0, sort_keys=True)
    print('Готово:', out, '- сообщений %d, строк BOOT %d, системных %d' % (len(msgs), sum(len(v) for v in groups.values()), len(wxt)))


if __name__ == '__main__':
    main()
