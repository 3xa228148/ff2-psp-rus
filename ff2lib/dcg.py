"""Плиточная графика движка (*_dcg, *_fhr): два формата, выбор по первым 4 байтам.

Тип 1 - плитки 8x8 по 4 бита на пиксель (Tiles).
    Заголовок: u32 1, u32 число плиток; дальше плитки по 32 байта (8 строк по 4 байта,
    младший полубайт - левый пиксель). Для редактирования плитки раскладываются на
    «холст» по 16 плиток в ряд: плитка N занимает x = (N % 16) * 8, y = (N // 16) * 8.

ACG2 - плитки 16x16 по 1 байту на пиксель (AcgTiles).
    Заголовок 16 байт: 'ACG2', u32 версия (в игре всегда 0x101), u32 число плиток N,
    u16 рядов плиток, u16 плиток в ряду; дальше N плиток по 256 байт (16 строк по 16
    байт, построчно). Плитка N занимает x = (N % per) * 16, y = (N // per) * 16.
    После плиток обычно идёт хвост (блок с 'LINK' и 'END' либо нули) - он сохраняется
    байт в байт, как и заголовок.

У обоих форматов холст может быть чуть больше числа плиток: последний ряд бывает
неполным, и пикселей этих плиток в файле нет (`put` по ним - ошибка).
Палитра лежит рядом в *_dcl (u32 3, u32 число цветов, цвета BGR555; у ACG2 - по
256 цветов на строку).
"""
import struct

PER_ROW = 16


class Tiles:
    """Формат 1: плитки 8x8, 4 бита на пиксель."""

    bpp = 4
    tile = 8

    def __init__(self, data):
        kind, n = struct.unpack('<II', data[:8])
        if kind != 1 or len(data) < 8 + 32 * n:
            raise ValueError('не плиточная графика типа 1')
        self.n = n
        self.w = PER_ROW * 8
        self.h = (n + PER_ROW - 1) // PER_ROW * 8
        self.rows = [[0] * self.w for _ in range(self.h)]
        for t in range(n):
            tile = data[8 + 32 * t:8 + 32 * t + 32]
            x0, y0 = (t % PER_ROW) * 8, (t // PER_ROW) * 8
            for y in range(8):
                for x in range(8):
                    b = tile[y * 4 + x // 2]
                    self.rows[y0 + y][x0 + x] = (b >> 4) if x & 1 else (b & 15)

    def get(self, x, y):
        return self.rows[y][x]

    def put(self, x, y, v):
        self.rows[y][x] = v & 15

    def blit(self, x0, y0, rows):
        for dy, row in enumerate(rows):
            for dx, v in enumerate(row):
                if not (0 <= x0 + dx < self.w and 0 <= y0 + dy < self.h):
                    raise ValueError('пиксель (%d, %d) за пределами картинки %dx%d' % (x0 + dx, y0 + dy, self.w, self.h))
                self.put(x0 + dx, y0 + dy, v)

    def save(self):
        out = bytearray(struct.pack('<II', 1, self.n))
        for t in range(self.n):
            x0, y0 = (t % PER_ROW) * 8, (t // PER_ROW) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    out.append(self.rows[y0 + y][x0 + x] | (self.rows[y0 + y][x0 + x + 1] << 4))
        return bytes(out)


class AcgTiles:
    """Формат ACG2: плитки 16x16, 1 байт на пиксель, после плиток возможен хвост."""

    MAGIC = b'ACG2'
    VERSION = 0x101
    bpp = 8
    tile = 16

    def __init__(self, data):
        if len(data) < 16:
            raise ValueError('файл ACG2 короче заголовка')
        if data[:4] != self.MAGIC:
            raise ValueError('не плиточная графика ACG2')
        self.version, self.n, self.rows_n, self.per = struct.unpack('<IIHH', data[4:16])
        if self.version != self.VERSION:
            raise ValueError('неизвестная версия ACG2: 0x%x (ожидается 0x%x)' % (self.version, self.VERSION))
        if 16 + self.n * 256 > len(data):
            raise ValueError('плитки ACG2 (%d по 256 байт) не помещаются в файл из %d байт' % (self.n, len(data)))
        if self.n and (self.rows_n == 0 or self.per == 0):
            raise ValueError('в заголовке ACG2 при %d плитках рядов и плиток в ряду должно быть больше нуля' % self.n)
        if self.rows_n * self.per < self.n:
            raise ValueError('сетка ACG2 %d на %d меньше числа плиток %d' % (self.per, self.rows_n, self.n))
        self.w = self.per * 16
        self.h = self.rows_n * 16
        self._hdr = bytes(data[:16])                      # заголовок - байт в байт
        self.trailing = bytes(data[16 + self.n * 256:])   # хвост (LINK/END, нули) - как есть
        body = bytes(data[16:16 + self.n * 256])
        self.rows = [[0] * self.w for _ in range(self.h)]
        for t in range(self.n):
            x0, y0 = (t % self.per) * 16, (t // self.per) * 16
            base = t * 256
            for y in range(16):
                self.rows[y0 + y][x0:x0 + 16] = body[base + y * 16:base + y * 16 + 16]

    def _tile_at(self, x, y):
        if not (0 <= x < self.w and 0 <= y < self.h):
            raise ValueError('пиксель (%d, %d) за пределами картинки %dx%d' % (x, y, self.w, self.h))
        t = (y // 16) * self.per + x // 16
        if t >= self.n:
            raise ValueError('пиксель (%d, %d) в неполном ряду: плитки %d в файле нет' % (x, y, t))
        return t

    def get(self, x, y):
        self._tile_at(x, y)
        return self.rows[y][x]

    def put(self, x, y, v):
        self._tile_at(x, y)
        self.rows[y][x] = v & 0xFF

    def blit(self, x0, y0, rows):
        for dy, row in enumerate(rows):
            for dx, v in enumerate(row):
                self.put(x0 + dx, y0 + dy, v)

    def save(self):
        out = bytearray(self._hdr)
        out += bytearray(self.n * 256)
        for t in range(self.n):
            x0, y0 = (t % self.per) * 16, (t // self.per) * 16
            base = 16 + t * 256
            for y in range(16):
                out[base + y * 16:base + y * 16 + 16] = bytes(self.rows[y0 + y][x0:x0 + 16])
        out += self.trailing
        return bytes(out)


def open_tiles(data):
    """Открыть плиточную графику любого из двух форматов по первым 4 байтам."""
    if data[:4] == AcgTiles.MAGIC:
        return AcgTiles(data)
    return Tiles(data)


def palette(data):
    kind, n = struct.unpack('<II', data[:8])
    return [struct.unpack('<H', data[8 + 2 * i:10 + 2 * i])[0] for i in range(n)]
