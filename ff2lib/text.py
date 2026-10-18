"""Тексты сообщений: mesdata_US_ein (сообщения), mesdata_US_gat (словарь фраз),
mesdata_US_wbl (смещения сообщений).

Кодировка английской версии - 1 байт на символ:
  0x00-0x09 цифры, 0x0A-0x23 A-Z, 0x24-0x3D a-z, 0x3E-0x68 знаки,
  0x81 многоточие, 0x69-0x80 и 0x82-0xB1 - кириллица (после русификации),
  0xB2 xx xx - ссылка на фразу словаря, 0xC9 xx xx - ключевое слово,
  0xB3-0xFC - прочие служебные коды, 0xFD - перевод строки, 0xFE - пробел,
  0xFF - конец сообщения.
Код символа переводится игрой в код SJIS по таблице в BOOT.BIN (ff2lib.boot),
а код SJIS - в глиф шрифта (ff2lib.font).

Текстовый файл перевода (UTF-8):
    # комментарии в начале
    === 0 ===
    Первая строка
    вторая строка
    === 1 ===
    ...
  {cXX}      служебный код XX (hex): {c02}..{c06} имена героев, {cba}/{cbc} цвет
  {kw:XXXX}  ссылка на ключевое слово (термин) - оставлять как есть
  {end}      код конца сообщения внутри сообщения
  {{         символ {
Словарные ссылки при экспорте раскрываются, при сборке словарь строится заново.
"""
import re
import struct

NEWLINE, SPACE, END, REF, KEYWORD = 0xFD, 0xFE, 0xFF, 0xB2, 0xC9
CONTROL_MIN = 0xB2

# знаки препинания английской таблицы (код -> символ), по таблице SJIS в BOOT.BIN
PUNCT = {
    0x3E: '、', 0x3F: '。', 0x40: ',', 0x41: '.', 0x42: '・', 0x43: ':', 0x44: '?', 0x45: '!',
    0x46: '゛', 0x47: '´', 0x48: '`', 0x49: '¨', 0x4A: '^', 0x4B: '_', 0x4C: "'", 0x4D: '“', 0x4E: '”',
    0x4F: '‘', 0x50: '’', 0x51: 'ー', 0x52: '－', 0x53: '＋', 0x54: '×', 0x55: '÷', 0x56: '＝',
    0x57: '」', 0x58: '「', 0x59: '　', 0x5A: '；', 0x5B: '（', 0x5C: '）', 0x5D: '［', 0x5E: '］',
    0x5F: '＞', 0x60: '＜', 0x61: '/', 0x62: '-', 0x63: '~', 0x64: '%', 0x65: '&', 0x66: '*',
    0x67: '@', 0x68: '§', 0x81: '…',
}

# кириллица: коды 0x69-0x80 и 0x82-0xAB (см. boot.CYR_CODES)
CYR_UPPER = 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ'
CYR_LOWER = 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя'
CYR_CODES = list(range(0x69, 0x81)) + list(range(0x82, 0xAC))   # 24 + 42 = 66 кодов
assert len(CYR_CODES) == 66


def build_tables():
    code2ch = {}
    for i in range(10):
        code2ch[i] = chr(48 + i)
    for i in range(26):
        code2ch[0x0A + i] = chr(65 + i)
        code2ch[0x24 + i] = chr(97 + i)
    code2ch.update(PUNCT)
    for code, ch in zip(CYR_CODES, CYR_UPPER + CYR_LOWER):
        code2ch[code] = ch
    code2ch[SPACE] = ' '
    ch2code = {v: k for k, v in code2ch.items()}
    # удобные замены при вводе
    ch2code['—'] = 0x62          # тире -> дефис
    ch2code['–'] = 0x62
    ch2code['«'] = 0x4D
    ch2code['»'] = 0x4E
    ch2code['"'] = 0x4D
    for ascii_ch, full in (('+', '＋'), ('=', '＝'), ('<', '＜'), ('>', '＞'), ('(', '（'), (')', '）'),
                           ('[', '［'), (']', '］'), (';', '；'), ('·', '・')):
        ch2code.setdefault(ascii_ch, ch2code[full])
    ch2code[' '] = SPACE
    return code2ch, ch2code


CODE2CH, CH2CODE = build_tables()


class TextError(Exception):
    pass


# ------------------------------------------------------------------ файлы игры
def parse_dict(gat):
    first = struct.unpack('<I', gat[:4])[0]
    n = first // 4
    offs = struct.unpack('<%dI' % n, gat[:first])
    out = []
    for i in range(n):
        a = offs[i]
        b = offs[i + 1] if i + 1 < n else len(gat)
        x = gat[a:b]
        j = x.find(bytes([END]))
        out.append(bytes(x[:j + 1] if j >= 0 else x))
    return out


def build_dict(entries):
    first = 4 * len(entries)
    offs = []
    body = bytearray()
    for e in entries:
        offs.append(first + len(body))
        body += e
    return struct.pack('<%dI' % len(entries), *offs) + bytes(body)


def parse_messages(ein, wbl):
    offs = struct.unpack('<%dH' % (len(wbl) // 2), wbl)
    out = []
    for i, a in enumerate(offs):
        b = offs[i + 1] if i + 1 < len(offs) else len(ein)
        m = bytes(ein[a:b])
        if i + 1 == len(offs):
            m = m.rstrip(b'\0')          # дополнение файла нулями
        out.append(m)
    return out


def build_messages(msgs):
    offs = []
    body = bytearray()
    for m in msgs:
        offs.append(len(body))
        body += m
    if len(body) > 0xFFFF:
        raise TextError('сообщения не помещаются в 64 КБ (%d байт) - словарь слишком мал' % len(body))
    return bytes(body), struct.pack('<%dH' % len(offs), *offs)


# ------------------------------------------------------------- коды <-> текст
def tokens(data):
    """-> [(kind, value)]: ('ch', code) | ('ref', n) | ('kw', n) | ('ctl', code)"""
    i = 0
    out = []
    while i < len(data):
        b = data[i]
        if b == REF or b == KEYWORD:
            if i + 2 >= len(data):
                raise TextError('обрезанный код %02X' % b)
            out.append(('ref' if b == REF else 'kw', data[i + 1] | (data[i + 2] << 8)))
            i += 3
        elif b >= CONTROL_MIN:
            out.append(('ctl', b))
            i += 1
        else:
            out.append(('ch', b))
            i += 1
    return out


def expand(data, dictionary):
    """Раскрыть словарные ссылки (без вложенности, как в игре)."""
    out = bytearray()
    for kind, v in tokens(data):
        if kind == 'ref':
            e = dictionary[v]
            out += e[:-1] if e.endswith(bytes([END])) else e
        elif kind == 'kw':
            out += bytes([KEYWORD, v & 0xFF, v >> 8])
        else:
            out.append(v)
    return bytes(out)


def decode(data):
    """Байты сообщения (без словарных ссылок) -> текст с метками."""
    if data.endswith(bytes([END])):
        data = data[:-1]
    out = []
    for kind, v in tokens(data):
        if kind == 'ch':
            ch = CODE2CH.get(v)
            if ch is None:
                out.append('{c%02x}' % v)
            elif ch == '{':
                out.append('{{')
            else:
                out.append(ch)
        elif kind == 'ctl':
            if v == NEWLINE:
                out.append('\n')
            elif v == SPACE:
                out.append(' ')
            elif v == END:
                out.append('{end}')
            else:
                out.append('{c%02x}' % v)
        elif kind == 'kw':
            out.append('{kw:%04x}' % v)
        else:
            raise TextError('нераскрытая словарная ссылка')
    return ''.join(out)


_TAG = re.compile(r'\{\{|\{c([0-9a-fA-F]{2})\}|\{kw:([0-9a-fA-F]{4})\}|\{end\}')


def encode(text, where=''):
    """Текст с метками -> байты сообщения с завершающим END."""
    out = bytearray()
    pos = 0
    for m in _TAG.finditer(text):
        _plain(text[pos:m.start()], out, where)
        tok = m.group(0)
        if tok == '{{':
            out.append(CH2CODE['{']) if '{' in CH2CODE else _bad('{', where)
        elif tok == '{end}':
            out.append(END)
        elif m.group(2) is not None:
            v = int(m.group(2), 16)
            out += bytes([KEYWORD, v & 0xFF, v >> 8])
        else:
            code = int(m.group(1), 16)
            if code in (REF, KEYWORD):
                raise TextError('%sкод {c%02x} нельзя использовать напрямую' % (where, code))
            out.append(code)
        pos = m.end()
    _plain(text[pos:], out, where)
    out.append(END)
    return bytes(out)


def _bad(ch, where):
    raise TextError('%sсимвола %r нет в шрифте' % (where, ch))


def _plain(s, out, where):
    for ch in s:
        if ch == '\n':
            out.append(NEWLINE)
        elif ch == '{':
            raise TextError('%sнепарная "{" (для символа { пишите {{)' % where)
        else:
            code = CH2CODE.get(ch)
            if code is None:
                _bad(ch, where)
            out.append(code)


# ------------------------------------------------------------- словарь заново
# коды, которые игра раскрывает через тот же буфер, что и фразы словаря:
# имена героев, ключевые слова, числа и названия показателей. Они должны стоять
# в тексте сообщения, а не внутри фразы словаря (иначе остаток фразы теряется).
EXPANDING = set(range(0xB3, 0xBA)) | set(range(0xC2, 0xC7)) | set(range(0xC9, 0xE5))


def pack_with_dictionary(messages, min_len=3, max_entries=None):
    """Сообщения (байты с END) -> (ein, gat, wbl, число фраз).

    Текст делится на строки (по FD/FF), а строки - на отрезки между раскрываемыми
    кодами (EXPANDING). Каждый отрезок длиннее min_len байт становится фразой
    словаря, в сообщении остаётся ссылка B2 lo hi. Фразы не вложены и не длиннее 254 байт."""
    segs = {}
    split = []
    for m in messages:
        parts = []           # [(сегмент bytes | ('inline', bytes)), ...]
        cur = bytearray()

        def flush():
            if cur:
                parts.append(bytes(cur))
                cur.clear()
        for kind, v in tokens(m):
            if kind == 'ref':
                raise TextError('в сообщениях не должно быть готовых ссылок')
            if kind == 'kw':
                flush()
                parts.append(('inline', bytes([KEYWORD, v & 0xFF, v >> 8])))
            elif kind == 'ctl' and (v in (NEWLINE, END) or v in EXPANDING):
                flush()
                parts.append(('inline', bytes([v])))
            else:
                cur.append(v)
        flush()
        split.append(parts)
        for sgm in parts:
            if isinstance(sgm, bytes) and len(sgm) > min_len:
                segs[sgm] = segs.get(sgm, 0) + 1
    order = sorted(segs, key=lambda x: (-segs[x] * len(x), x))
    if max_entries is not None and len(order) > max_entries:
        order = order[:max_entries]
    index = {x: i for i, x in enumerate(order)}
    for x in order:
        if len(x) + 1 > 254:
            raise TextError('строка длиннее 254 байт: %r' % x[:20])
    msgs = []
    for parts in split:
        b = bytearray()
        for sgm in parts:
            if isinstance(sgm, tuple):
                b += sgm[1]
            elif sgm in index:
                i = index[sgm]
                b += bytes([REF, i & 0xFF, i >> 8])
            else:
                b += sgm
        msgs.append(bytes(b))
    ein, wbl = build_messages(msgs)
    gat = build_dict([x + bytes([END]) for x in order])
    return ein, gat, wbl, len(order)


# ------------------------------------------------------------- текстовые файлы
_ENTRY = re.compile(r'^=== (\d+) ===$', re.M)


def write_text_file(path, items, comments, first=0):
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lines = ['# ' + c for c in comments]
    for k, t in enumerate(items):
        lines.append('=== %d ===' % (first + k))
        lines.append(t)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def read_text_file(path):
    """-> {номер: текст}"""
    with open(path, encoding='utf-8-sig') as f:
        data = f.read().replace('\r\n', '\n')
    marks = list(_ENTRY.finditer(data))
    if not marks:
        raise TextError('%s: нет записей (=== N ===)' % path)
    out = {}
    for k, m in enumerate(marks):
        start = m.end() + 1
        end = marks[k + 1].start() if k + 1 < len(marks) else len(data)
        body = data[start:end]
        if body.endswith('\n'):
            body = body[:-1]
        n = int(m.group(1))
        if n in out:
            raise TextError('%s: запись %d повторяется' % (path, n))
        out[n] = body
    return out
