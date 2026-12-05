#!/usr/bin/env python3
"""Собрать наборы кириллических глифов для шрифтов FF2 из шрифтов перевода FF1
(тот же стиль, высоты 18 и 12). Недостающие буквы (Ъ, Й, ъ) составляются из
имеющихся. Результат - текстовые файлы translation/fonts/<шрифт>.cyrillic.txt.

    python3 tools/make_cyrillic.py ПАПКА_FF1_РЕПОЗИТОРИЯ
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from ff2lib import font as F   # noqa: E402
from ff2lib import console     # noqa: E402

CYR = 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя'
# предпочтительные шрифты FF1 (одинаковый генератор, ровный стиль)
PREFER = {18: ['FM_EXTERN18US/FM_EXTERN18US', 'FM_MSBK_LGUS/FM_MSBK_LGUS', 'FM_GARELLY_LGUS/FM_GARELLY_LGUS',
               'USEVM0A01/_MAP0A01', 'USEVMEX03S07/_MAPEX03S07', 'USEVMCMN/_CMNMSG'],
          12: ['FM_EXTERN12US/FM_EXTERN12US', 'FM_CAMPUS/FM_CAMPUS', 'FM_SAVE_LOADUS/FM_SAVE_LOADUS',
               'FONT_BATTLEUS/FONT_BATTLEUS', 'FM_SHOPUS/FM_SHOPUS']}


def load_ff1(root):
    sys.path.insert(0, root)
    from ff1lib import font as fontmod, gim as gimmod
    fonts = {}
    base = os.path.join(root, 'translation', 'fonts')
    for dp, _, fns in os.walk(base):
        for fn in fns:
            if not fn.endswith('.charmap.txt'):
                continue
            b = os.path.join(dp, fn[:-len('.charmap.txt')])
            fif = fontmod.Fif(open(b + '.FIF', 'rb').read())
            g = gimmod.Gim(open(b + '.GIM', 'rb').read())
            chars = fontmod.load_charmap(b + '.charmap.txt', fif.count)
            glyphs = {}
            for i, ch in enumerate(chars):
                if ch in CYR or ch in 'ABCEHKMOPTXaceopxy':
                    x, y, w = fif.glyphs[i]
                    rows = [[g.get(x + c, y + r) for c in range(w)] for r in range(fif.height)]
                    glyphs[ch] = F.Glyph(w, rows)
            fonts[os.path.relpath(b, base).replace(os.sep, '/')] = (fif.height, glyphs)
    return fonts


def trim(g):
    """Убрать пустые столбцы справа за пределами ширины (ширина = шаг курсора, оставляем)."""
    return g


def compose_hard_sign(soft):
    """Ъ из Ь: сдвиг вправо на 3 пикселя, сверху слева горизонтальная засечка
    с коротким штрихом вниз."""
    g = soft.copy()
    shift = 3
    rows = [[0] * shift + r for r in g.rows]
    top = next(i for i, r in enumerate(rows) if any(r))
    stem = next(c for c, v in enumerate(rows[top]) if v)   # левый край штриха
    for c in range(max(0, stem - shift), stem):
        rows[top][c] = 15
    if top + 1 < len(rows):
        rows[top + 1][max(0, stem - shift)] = 12
    g.rows = rows
    g.width = soft.width + shift
    return g


def compose_short_i(i_glyph, j_glyph, cap=False):
    """Й из И (или й из и): бреве берём из строчной й, если есть, иначе рисуем."""
    g = i_glyph.copy()
    top = next(k for k, r in enumerate(g.rows) if any(r))
    w = g.width
    mid = w // 2
    # бреве: три пикселя дугой на 2 строки выше буквы
    y = top - 2 if cap else top - 3
    if y < 0:
        y = 0
    for c, v in ((mid - 2, 9), (mid - 1, 15), (mid, 15), (mid + 1, 9)):
        if 0 <= c < w:
            g.rows[y][c] = max(g.rows[y][c], v)
    for c, v in ((mid - 3, 8), (mid + 2, 8)):
        if 0 <= c < w and y - 1 >= 0:
            g.rows[y - 1][c] = max(g.rows[y - 1][c], v)
    return g


def collect(fonts, height):
    out = {}
    order = PREFER[height] + sorted(n for n, (h, _) in fonts.items() if h == height)
    for name in order:
        if name not in fonts or fonts[name][0] != height:
            continue
        for ch, g in fonts[name][1].items():
            if ch in CYR and ch not in out:
                out[ch] = g.copy()
    # латинские двойники вместо отсутствующих
    twins = {'А': 'A', 'В': 'B', 'Е': 'E', 'К': 'K', 'М': 'M', 'Н': 'H', 'О': 'O', 'Р': 'P', 'С': 'C', 'Т': 'T', 'Х': 'X',
             'а': 'a', 'е': 'e', 'о': 'o', 'р': 'p', 'с': 'c', 'у': 'y', 'х': 'x'}
    base = fonts[PREFER[height][0]][1]
    for cyr, lat in twins.items():
        if cyr not in out and lat in base:
            out[cyr] = base[lat].copy()
    if 'Ё' not in out and 'Е' in out:
        g = out['Е'].copy()
        top = next(k for k, r in enumerate(g.rows) if any(r))
        y = max(0, top - 2)
        for c in (g.width // 2 - 2, g.width // 2 + 1):
            if 0 <= c < g.width:
                g.rows[y][c] = 15
        out['Ё'] = g
    if 'Й' not in out and 'И' in out:
        out['Й'] = compose_short_i(out['И'], out.get('й'), cap=True)
    if 'Ъ' not in out and 'Ь' in out:
        out['Ъ'] = compose_hard_sign(out['Ь'])
    if 'ъ' not in out and 'ь' in out:
        out['ъ'] = compose_hard_sign(out['ь'])
    missing = [c for c in CYR if c not in out]
    return out, missing


def save(path, glyphs, height, title):
    lines = ['# Кириллические глифы для шрифта %s (высота строки %d).' % (title, height),
             '# Формат: "=== Буква === ширина", далее строки растра: цифра hex = яркость 1-15, точка = пусто.',
             '# Ширина - шаг курсора; рисунок может быть уже. Источник: шрифты перевода FF1 (3xa228148/ff1-psp-rus).',
             '']
    for ch in CYR:
        if ch not in glyphs:
            continue
        g = glyphs[ch]
        lines.append('=== %s === %d' % (ch, g.width))
        lines.append(F.glyph_to_text(g))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def main():
    console.setup()          # UTF-8 и при перенаправленном выводе (Windows)
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'ff1-psp-rus')
    fonts = load_ff1(root)
    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'translation', 'fonts')
    os.makedirs(outdir, exist_ok=True)
    for height, fname in ((18, 'font12a12'), (12, 'font8x8')):
        glyphs, missing = collect(fonts, height)
        save(os.path.join(outdir, fname + '.cyrillic.txt'), glyphs, height, fname)
        print('%s: %d глифов, нет: %s' % (fname, len(glyphs), ''.join(missing) or '-'))


if __name__ == '__main__':
    main()
