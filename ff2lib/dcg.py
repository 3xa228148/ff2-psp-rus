"""Плиточная графика движка (*_dcg): тип 1 - плитки 8x8 по 4 бита на пиксель.

Заголовок: u32 1, u32 число плиток; дальше плитки по 32 байта (8 строк по 4 байта,
младший полубайт - левый пиксель). Для редактирования плитки раскладываются на
«холст» по 16 плиток в ряд: плитка N занимает x = (N % 16) * 8, y = (N // 16) * 8.
Палитра лежит в файле *_dcl (u32 3, u32 число цветов, цвета BGR555)."""
import struct

PER_ROW = 16


class Tiles:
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


def palette(data):
    kind, n = struct.unpack('<II', data[:8])
    return [struct.unpack('<H', data[8 + 2 * i:10 + 2 * i])[0] for i in range(n)]
