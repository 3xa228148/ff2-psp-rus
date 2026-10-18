"""Шрифты игры (font12a12, font8x8, font6x8, jp_*).

Файл: u8 высота строки, u8 бит на пиксель (4), u16 число ячеек таблицы (8256),
затем u32 смещение глифа для каждой ячейки (0 - глифа нет), затем глифы.
Ячейка таблицы для кода SJIS (hi, lo): (hi & 0x3f) * 192 + (lo - 0x40).
Глиф: u8 ширина (она же шаг курсора), u8 байт в строке (= ceil(ширина/2)),
затем высота строк по 2 пикселя на байт (младший полубайт - левый пиксель),
значение 0..15 - яркость (альфа). Байты растра хранятся обфусцированными:
    в файле = ((пиксели ^ 0xAE) + 0xC3) & 0xFF,   пустой байт = 0x71.
"""
import struct

ROW = 192


def sjis_index(code):
    """Номер ячейки таблицы глифов для кода SJIS (или кода без старшего бита)."""
    return ((code >> 8) & 0x3f) * ROW + ((code & 0xff) - 0x40)


def index_sjis(idx):
    return (((idx // ROW) | 0x80) << 8) | (idx % ROW + 0x40)


def decode_byte(b):
    return ((b - 0xC3) & 0xFF) ^ 0xAE


def encode_byte(p):
    return ((p ^ 0xAE) + 0xC3) & 0xFF


class Glyph:
    __slots__ = ('width', 'rows')

    def __init__(self, width, rows):
        self.width = width          # ширина в пикселях = шаг курсора
        self.rows = rows            # список строк, строка - список значений 0..15

    @property
    def height(self):
        return len(self.rows)

    def copy(self):
        return Glyph(self.width, [list(r) for r in self.rows])


class Font:
    def __init__(self, data):
        self.height, self.bpp, self.count = struct.unpack('<BBH', data[:4])
        if self.bpp != 4:
            raise ValueError('поддерживаются только шрифты 4 бита/пиксель')
        offs = struct.unpack('<%dI' % self.count, data[4:4 + 4 * self.count])
        self.glyphs = {}
        for i, o in enumerate(offs):
            if o:
                self.glyphs[i] = self._parse_glyph(data, o)
        self.raw = data

    def _parse_glyph(self, data, o):
        w, stride = data[o], data[o + 1]
        rows = []
        p = o + 2
        for _ in range(self.height):
            line = data[p:p + stride]
            p += stride
            px = []
            for b in line:
                v = decode_byte(b)
                px.append(v & 15)
                px.append(v >> 4)
            rows.append(px[:w])
        return Glyph(w, rows)

    def get(self, code):
        """Глиф по коду SJIS (или None)."""
        return self.glyphs.get(sjis_index(code))

    def put(self, code, glyph):
        if glyph.height != self.height:
            raise ValueError('высота глифа %d, а шрифта %d' % (glyph.height, self.height))
        self.glyphs[sjis_index(code)] = glyph

    def width(self, code):
        g = self.get(code)
        return g.width if g else 0

    def save(self):
        hdr = struct.pack('<BBH', self.height, self.bpp, self.count)
        table = [0] * self.count
        body = bytearray()
        base = 4 + 4 * self.count
        for i in sorted(self.glyphs):
            g = self.glyphs[i]
            table[i] = base + len(body)
            stride = (g.width + 1) // 2
            body.append(g.width)
            body.append(stride)
            for row in g.rows:
                px = list(row[:g.width]) + [0] * (2 * stride - g.width)
                for k in range(stride):
                    body.append(encode_byte((px[2 * k] & 15) | ((px[2 * k + 1] & 15) << 4)))
        return hdr + struct.pack('<%dI' % self.count, *table) + bytes(body)


# ------------------------------------------------------------- текстовый вид
def glyph_to_text(g):
    return '\n'.join(''.join('%x' % v if v else '.' for v in row) for row in g.rows)


def glyph_from_text(width, lines):
    rows = []
    for line in lines:
        rows.append([0 if ch == '.' else int(ch, 16) for ch in line.strip()][:width] + [0] * max(0, width - len(line.strip())))
    return Glyph(width, rows)
