#!/usr/bin/env python3
"""Нарисовать русский текст в картинках игры шрифтом font8x8 (для авторов).

Сейчас это надпись при проверке карты памяти на старте
(wakeup_sac/save_warning_US_1_jim и _2_jim) и подсказка «Назад» в бою
(плитки файла FF2_BattleIcon_U_dcg, рисуется по образцу ниже). Результат -
текстовые сетки translation/graphics/**/*.txt, которые русификатор накладывает
на картинки.

    python3 tools/make_graphics.py ОБРАЗ.iso
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from ff2lib import arcv, boot, font, gim, image, sszl  # noqa: E402
from ff2lib import project as projmod  # noqa: E402
from ff2lib import console  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
LINES = ['Проверка Memory Stick Duo™.', 'Не вынимайте карту памяти.']


def nearest(palette_alphas, a):
    return min(range(len(palette_alphas)), key=lambda i: abs(palette_alphas[i] - a))


# Подсказка «Назад» в бою: буквы 8 пикселей высотой в стиле оригинала «Back».
# 2 - белый, 3 - серая тень (левый край буквы), 1 - чёрное внутри буквы; обводка добавляется сама.
BACK_CAPS = {'Н': ['31112', '31112', '31112', '32222', '31112', '31112']}      # строки 1-6
BACK_LOWER = {'а': ['3222', '1112', '3222', '3112', '3222'],                      # строки 2-6
              'з': ['3222', '1112', '1322', '1112', '3222'],
              'д': ['13221', '13121', '13121', '32222', '31112']}
BACK_WORD = 'Назад'
BACK_TILES = (55, 32)        # первая плитка надписи и ширина в пикселях (4 плитки)


def draw_back():
    width = BACK_TILES[1]
    g = [[0] * width for _ in range(8)]
    x = 3
    for ch in BACK_WORD:
        rows, y0 = (BACK_CAPS[ch], 1) if ch in BACK_CAPS else (BACK_LOWER[ch], 2)
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                g[y0 + r][x + c] = int(v)
        x += len(rows[0]) + 1
    if x > width:
        sys.exit('надпись %r шире %d px' % (BACK_WORD, width))
    out = [row[:] for row in g]
    for y in range(8):
        for xx in range(width):
            if not g[y][xx] and any(0 <= y + dy < 8 and 0 <= xx + dx < width and g[y + dy][xx + dx]
                                    for dy in (-1, 0, 1) for dx in (-1, 0, 1)):
                out[y][xx] = 1
    tile = BACK_TILES[0]
    path = os.path.join(ROOT, 'translation', 'graphics', 'FF2_BattleIcon_U_dcg.txt')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Подсказка «Назад» в бою (плитки %d-%d файла FF2_BattleIcon_U_dcg, 8x8, 4 бита на пиксель).\n'
                % (tile, tile + width // 8 - 1))
        f.write('# Номера цветов палитры FF2_BattleIcon_U_dcl: 0 - прозрачный, 1 - чёрная обводка, 2 - белый, 3 - серая тень.\n')
        f.write('# Холст: 16 плиток в ряд, плитка N -> x = (N % 16) * 8, y = (N // 16) * 8. Сетку создаёт tools/make_graphics.py.\n')
        f.write('@at %d %d\n' % ((tile % 16) * 8, (tile // 16) * 8))
        f.write('\n'.join(''.join('%x' % v for v in row) for row in out) + '\n')
    print('Готово: translation/graphics/FF2_BattleIcon_U_dcg.txt')


def main():
    console.setup()          # UTF-8 и при перенаправленном выводе (Windows)
    draw_back()
    iso = image.read_image(sys.argv[1])
    data = image.read_file(iso, projmod.DATA)
    ents = arcv.parse(data)
    pack = arcv.files(arcv.get(data, ents, 'wakeup_sac'))
    f8 = font.Font(sszl.decompress(pack['font8x8']))
    proj = projmod.Project(os.path.join(ROOT, 'translation'))
    for ch, g in proj.glyphs['font8x8'].items():
        f8.put(boot._BOOT_CODES[ch], g)
    bootbin = image.read_file(iso, projmod.BOOT)
    ascii_tbl = boot.read_u16_table(bootbin, boot.TABLE_ASCII, 256)
    g1 = gim.Gim(sszl.decompress(pack['save_warning_US_1_jim']))
    g2 = gim.Gim(sszl.decompress(pack['save_warning_US_2_jim']))
    alphas1 = [255, 111, 47, 190, 238, 142, 222, 80, 206, 255, 36, 173, 126, 95, 65, 158]
    alphas1[0] = 0
    # знак ™ берём из оригинала (вторая картинка, строка 1)
    tm = g2.region(3, 5, 10, 9)
    tm_w = 10
    canvas = [[0] * g1.w for _ in range(g1.h)]
    for li, text in enumerate(LINES):
        x, top = 24, 4 + 12 * li
        for ch in text:
            if ch == '™':
                for r, row in enumerate(tm):
                    for c, v in enumerate(row):
                        if v and x + c < g1.w:
                            canvas[top + 1 + r][x + c] = v
                x += tm_w
                continue
            code = ascii_tbl[ord(ch)] if ord(ch) < 128 else boot._BOOT_CODES[ch]
            gl = f8.get(code)
            if gl is None:
                sys.exit('нет глифа %r' % ch)
            for r, row in enumerate(gl.rows):
                for c, v in enumerate(row):
                    if v and top + r < g1.h and x + c < g1.w:
                        canvas[top + r][x + c] = nearest(alphas1, v * 17)
            x += gl.width
        print('  %r: %d px' % (text, x))
        if x > g1.w:
            sys.exit('строка %r не помещается (%d px)' % (text, x))
    out = os.path.join(ROOT, 'translation', 'graphics', 'wakeup_sac')
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'save_warning_US_1_jim.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Надпись при проверке карты памяти (wakeup_sac / save_warning_US_1_jim): номера цветов палитры (hex), по строкам.\n@at 0 0\n')
        f.write('\n'.join(''.join('%x' % v for v in row) for row in canvas) + '\n')
    with open(os.path.join(out, 'save_warning_US_2_jim.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Продолжение надписи (вторая картинка): после перевода пустая.\n@at 0 0\n')
        f.write('\n'.join('0' * g2.w for _ in range(g2.h)) + '\n')
    print('Готово: translation/graphics/wakeup_sac/')


if __name__ == '__main__':
    main()
