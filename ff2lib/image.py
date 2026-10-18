"""Образы дисков: ISO, CSO (v1, v2), ZSO и файловая система ISO9660.

Кроме чтения и записи файла на место поддерживается замена файла данными
другого размера: файлы, лежащие на диске после него, сдвигаются, а записи
каталога и размер тома исправляются.
"""
import struct
import zlib

SECTOR = 2048


class ImageError(Exception):
    pass


def lz4_block(src, limit):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        i += lit
        if i >= n or len(out) >= limit:
            break
        off = src[i] | (src[i + 1] << 8)
        i += 2
        ml = token & 15
        if ml == 15:
            while True:
                b = src[i]
                i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(out) - off
        if off >= ml:
            out += out[start:start + ml]
        else:
            for k in range(ml):
                out.append(out[start + k])
    return bytes(out)


def read_image(path):
    """Прочитать образ (ISO, CSO v1/v2 или ZSO) -> bytearray с обычным ISO."""
    with open(path, 'rb') as f:
        data = f.read()
    magic = data[:4]
    if magic not in (b'CISO', b'ZISO'):
        return bytearray(data)
    hsize, total, bsize, ver, align = struct.unpack('<IQIBB', data[4:22])
    if hsize < 24:
        hsize = 24
    n = (total + bsize - 1) // bsize
    idx = struct.unpack('<%dI' % (n + 1), data[hsize:hsize + 4 * (n + 1)])
    out = bytearray()
    for i in range(n):
        a = (idx[i] & 0x7FFFFFFF) << align
        b = (idx[i + 1] & 0x7FFFFFFF) << align
        flag = idx[i] & 0x80000000
        blk = data[a:b]
        if magic == b'ZISO':
            out += blk[:bsize] if flag else lz4_block(blk, bsize)[:bsize]
        elif ver >= 2:
            if len(blk) >= bsize:
                out += blk[:bsize]
            elif flag:
                out += lz4_block(blk, bsize)[:bsize]
            else:
                out += zlib.decompressobj(-15).decompress(blk)[:bsize]
        else:
            out += blk[:bsize] if flag else zlib.decompressobj(-15).decompress(blk)[:bsize]
    return out[:total]


def write_image(path, iso, progress=None):
    """Записать образ: .cso -> CSO v1 (совместим со всеми прошивками), иначе ISO."""
    if not path.lower().endswith('.cso'):
        with open(path, 'wb') as f:
            f.write(iso)
        return
    total = len(iso)
    n = (total + SECTOR - 1) // SECTOR
    hdr = b'CISO' + struct.pack('<IQIBB2x', 24, total, SECTOR, 1, 0)
    pos = 24 + 4 * (n + 1)
    idx, blocks = [], []
    for i in range(n):
        blk = bytes(iso[i * SECTOR:(i + 1) * SECTOR]).ljust(SECTOR, b'\0')
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        z = c.compress(blk) + c.flush()
        if len(z) >= SECTOR:
            idx.append(pos | 0x80000000)
            blocks.append(blk)
            pos += SECTOR
        else:
            idx.append(pos)
            blocks.append(z)
            pos += len(z)
        if progress and i % 8192 == 0:
            progress(i, n)
    idx.append(pos)
    with open(path, 'wb') as f:
        f.write(hdr)
        f.write(struct.pack('<%dI' % len(idx), *idx))
        for b in blocks:
            f.write(b)


def is_iso9660(iso):
    return len(iso) > 17 * SECTOR and iso[16 * SECTOR + 1:16 * SECTOR + 6] == b'CD001'


def _dir_records(iso, lba, size):
    """Записи каталога -> [(позиция записи в образе, имя, lba, размер, флаги)]."""
    out = []
    data = iso[lba * SECTOR:lba * SECTOR + size]
    i = 0
    while i < len(data):
        ln = data[i]
        if ln == 0:
            i = (i // SECTOR + 1) * SECTOR
            continue
        rec = data[i:i + ln]
        name = rec[33:33 + rec[32]].decode('latin1').split(';')[0]
        out.append((lba * SECTOR + i, name, struct.unpack('<I', rec[2:6])[0],
                    struct.unpack('<I', rec[10:14])[0], rec[25]))
        i += ln
    return out


def walk(iso):
    """Все файлы образа -> {путь: (позиция записи каталога, lba, размер)}."""
    root = iso[16 * SECTOR + 156:16 * SECTOR + 190]
    lba, size = struct.unpack('<I', root[2:6])[0], struct.unpack('<I', root[10:14])[0]
    out = {}

    def rec(lba, size, prefix):
        for pos, name, l2, s2, flags in _dir_records(iso, lba, size):
            if name in ('\x00', '\x01'):
                continue
            path = prefix + '/' + name
            if flags & 2:
                rec(l2, s2, path)
            else:
                out[path.upper()] = (pos, l2, s2)
    rec(lba, size, '')
    return out


def find_file(iso, path):
    """Найти файл в ISO9660 -> (lba, size). LookupError, если файла нет."""
    files = walk(iso)
    key = '/' + path.strip('/').upper()
    if key not in files:
        raise LookupError(path)
    pos, lba, size = files[key]
    return lba, size


def read_file(iso, path):
    lba, size = find_file(iso, path)
    return bytes(iso[lba * SECTOR:lba * SECTOR + size])


def write_file(iso, path, data):
    """Заменить содержимое файла того же размера (на месте)."""
    lba, size = find_file(iso, path)
    if len(data) != size:
        raise ImageError('размер %s изменился (%d -> %d)' % (path, size, len(data)))
    iso[lba * SECTOR:lba * SECTOR + size] = data


def _set_record(iso, pos, lba, size):
    iso[pos + 2:pos + 6] = struct.pack('<I', lba)
    iso[pos + 6:pos + 10] = struct.pack('>I', lba)
    iso[pos + 10:pos + 14] = struct.pack('<I', size)
    iso[pos + 14:pos + 18] = struct.pack('>I', size)


def replace_file(iso, path, data):
    """Заменить файл данными любого размера -> новый образ (bytearray).

    Если новые данные не длиннее старого места (с учётом секторов), пишутся на
    место. Иначе все файлы, лежащие дальше, сдвигаются на целое число секторов
    (кратное 16, как в оригинальной разметке), записи каталога и размер тома
    исправляются. Каталоги и таблицы путей не двигаются (они в начале диска)."""
    files = walk(iso)
    key = '/' + path.strip('/').upper()
    if key not in files:
        raise LookupError(path)
    pos, lba, size = files[key]
    old_sectors = (size + SECTOR - 1) // SECTOR
    new_sectors = (len(data) + SECTOR - 1) // SECTOR
    if new_sectors <= old_sectors:
        iso[lba * SECTOR:lba * SECTOR + len(data)] = data
        iso[lba * SECTOR + len(data):(lba + old_sectors) * SECTOR] = b'\0' * (old_sectors * SECTOR - len(data))
        _set_record(iso, pos, lba, len(data))
        return iso
    delta = new_sectors - old_sectors
    delta = (delta + 15) // 16 * 16
    cut = (lba + old_sectors) * SECTOR
    tail = bytes(iso[cut:])
    head = bytearray(iso[:lba * SECTOR])
    head += data
    head += b'\0' * ((lba + old_sectors + delta) * SECTOR - len(head))
    new = head + tail
    _set_record(new, pos, lba, len(data))
    for k, (p, l, s) in files.items():
        if l > lba:
            _set_record(new, p, l + delta, s)
    total = len(new) // SECTOR
    pvd = 16 * SECTOR
    new[pvd + 80:pvd + 84] = struct.pack('<I', total)
    new[pvd + 84:pvd + 88] = struct.pack('>I', total)
    return new
