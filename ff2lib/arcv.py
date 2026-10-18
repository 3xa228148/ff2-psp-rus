"""Архивы ARCV: ff2_data.bin и вложенные контейнеры *_sac.

Заголовок 64 байта: 'ARCV', u32 число файлов, u32 размер, u32 размер,
u32 контрольное значение, остальное нули. Затем записи по 64 байта:
u32 смещение, u32 размер, имя (48 байт), u32 размер после распаковки
(в этой игре всегда равен размеру), u32 0.
В ff2_data.bin данные выровнены на 2048 байт (сектор диска), во вложенных
архивах идут вплотную. Игра ищет файлы по имени, поэтому имена и их порядок
сохраняются.
"""
import struct

HDR = 64
ENT = 64


class Entry:
    __slots__ = ('name', 'offset', 'size', 'dsize', 'extra', 'raw_name')

    def __init__(self, name, offset, size, dsize, extra, raw_name):
        self.name, self.offset, self.size, self.dsize, self.extra, self.raw_name = \
            name, offset, size, dsize, extra, raw_name


def is_arcv(b):
    return len(b) >= HDR and b[:4] == b'ARCV'


def parse(b):
    if not is_arcv(b):
        raise ValueError('не ARCV')
    cnt = struct.unpack('<I', b[4:8])[0]
    ents = []
    for i in range(cnt):
        e = b[HDR + i * ENT:HDR + (i + 1) * ENT]
        off, sz = struct.unpack('<II', e[:8])
        raw_name = e[8:56]
        name = raw_name.split(b'\0')[0].decode('latin1')
        dsz, extra = struct.unpack('<II', e[56:64])
        ents.append(Entry(name, off, sz, dsz, extra, raw_name))
    return ents


def header_check(b):
    return struct.unpack('<I', b[16:20])[0]


def files(b):
    return {e.name: b[e.offset:e.offset + e.size] for e in parse(b)}


def get(b, ents, name):
    for e in ents:
        if e.name == name:
            return b[e.offset:e.offset + e.size]
    raise KeyError(name)


def build(orig, replace, align=1, total=None):
    """Пересобрать архив: порядок и имена записей как в orig,
    replace = {имя: новые данные}. align - выравнивание данных (2048 для
    ff2_data.bin, 1 для вложенных). total - дополнить нулями до размера."""
    ents = parse(orig)
    check = struct.unpack('<I', orig[16:20])[0]
    cnt = len(ents)
    datas = [replace.get(e.name, orig[e.offset:e.offset + e.size]) for e in ents]
    pos = HDR + ENT * cnt
    pos = (pos + align - 1) // align * align
    offs = []
    body = bytearray()
    for i, e in enumerate(ents):
        if i:
            pad = -(pos + len(body)) % align
            body += b'\0' * pad
        offs.append(pos + len(body))
        body += datas[i]
    size = pos + len(body)
    if total is not None:
        if total < size:
            raise OverflowError('архив %d байт не помещается в %d' % (size, total))
    else:
        total = size
    hdr = bytearray(b'ARCV' + struct.pack('<IIII', cnt, total, total, check))
    hdr += b'\0' * (HDR - len(hdr))
    for i, e in enumerate(ents):
        hdr += struct.pack('<II', offs[i], len(datas[i])) + e.raw_name + struct.pack('<II', len(datas[i]), e.extra)
    hdr += b'\0' * (pos - len(hdr))
    out = bytes(hdr) + bytes(body)
    return out + b'\0' * (total - len(out))
