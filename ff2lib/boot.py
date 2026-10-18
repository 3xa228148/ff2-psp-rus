"""BOOT.BIN: строки названий и меню, таблицы кодов символов.

Строки игры хранятся тройками (английская, японская, японская каной) подряд,
за ними идут три указателя на них. Игра берёт указатель по номеру языка.
Таблицы:
  ASCII -> SJIS (256 x u16) - для строк BOOT.BIN;
  код сообщения -> SJIS (2 копии по 0xB2 x u16) - для текстов сообщений;
  число фраз словаря (u32) для каждого языка.
"""
import re
import struct

ELF_VADDR = 0x08804000
ELF_FILE = 0x54

TABLE_ASCII = 0x08A9A804        # 256 x u16
TABLE_MSG = (0x08AA77FC, 0x08AA8200)   # 0xB2 x u16 каждая
DICT_COUNTS = 0x08B58220        # 3 x u32 (US, JPH, JPK)

# SJIS-коды кириллицы в строке 0x85 (свободна во всех шрифтах игры)
CYR_SJIS_UPPER = [0x8540 + i for i in range(33)]
CYR_SJIS_LOWER = [0x8570 + i for i in range(33)]
assert 0x8570 + 32 < 0x85A0


def v2o(va):
    return va - ELF_VADDR + ELF_FILE


def o2v(o):
    return o - ELF_FILE + ELF_VADDR


class Record:
    """Тройка строк: en, jp, kana (bytes без завершающего нуля) и позиция указателей."""
    __slots__ = ('ptr_off', 'strs', 'str_offs', 'slot')

    def __init__(self, ptr_off, strs, str_offs):
        self.ptr_off = ptr_off          # смещение в файле тройки указателей
        self.strs = strs                # [en, jp, kana]
        self.str_offs = str_offs        # смещения строк в файле
        # сколько байт занимает каждая строка вместе с дополнением до следующей
        self.slot = [str_offs[1] - str_offs[0], str_offs[2] - str_offs[1], ptr_off - str_offs[2]]


def cstr(b, o):
    j = b.find(b'\0', o)
    return b[o:j]


def find_records(b, start=0x27C000):
    """Все тройки строк в BOOT.BIN (по позиции указателей)."""
    lo_v, hi_v = ELF_VADDR, ELF_VADDR + len(b) - ELF_FILE
    recs = []
    for o in range(start & ~3, len(b) - 12, 4):
        p0, p1, p2 = struct.unpack('<III', b[o:o + 12])
        if not (lo_v <= p0 < p1 < p2 < hi_v):
            continue
        va = o2v(o)
        if not (p2 < va and va - p0 < 0x400):
            continue
        s = [cstr(b, v2o(p)) for p in (p0, p1, p2)]
        if any(32 > c or c > 126 for c in s[0] if c not in (10, 13)):
            continue
        if not (p0 + len(s[0]) < p1 and p1 + len(s[1]) < p2 and p2 + len(s[2]) < va):
            continue
        recs.append(Record(o, s, [v2o(p0), v2o(p1), v2o(p2)]))
    return recs


def read_u16_table(b, va, n):
    o = v2o(va)
    return list(struct.unpack('<%dH' % n, b[o:o + 2 * n]))


def write_u16_table(b, va, values):
    o = v2o(va)
    b[o:o + 2 * len(values)] = struct.pack('<%dH' % len(values), *values)


def patch_tables(boot, msg_codes, dict_count):
    """Прописать кириллицу в таблицы кодов сообщений и число фраз словаря.
    boot - bytearray, msg_codes - коды сообщений для АБВ...Яабв...я (66 кодов)."""
    sjis = CYR_SJIS_UPPER + CYR_SJIS_LOWER
    for va in TABLE_MSG:
        t = read_u16_table(boot, va, 0xB2)
        for code, s in zip(msg_codes, sjis):
            t[code] = s
        write_u16_table(boot, va, t)
    o = v2o(DICT_COUNTS)
    boot[o:o + 4] = struct.pack('<I', dict_count)


CYR_UPPER = 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ'
CYR_LOWER = 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя'
_SJIS_EXTRA = {'«': 0x8167, '»': 0x8168, '“': 0x8167, '”': 0x8168, '—': 0x815C, '–': 0x815D, '…': 0x8163,
               '‘': 0x8165, '’': 0x8166, '×': 0x817E, '°': 0x818B, '№': 0x8782}
_BOOT_CODES = {}
for _i, _ch in enumerate(CYR_UPPER):
    _BOOT_CODES[_ch] = CYR_SJIS_UPPER[_i]
for _i, _ch in enumerate(CYR_LOWER):
    _BOOT_CODES[_ch] = CYR_SJIS_LOWER[_i]
_BOOT_CODES.update(_SJIS_EXTRA)


def encode_string(s):
    """Строка -> байты для BOOT.BIN: ASCII как есть, кириллица и
    типографские знаки - двухбайтовыми кодами SJIS (отрисовщик строк
    сам распознаёт двухбайтовые коды, как в японских строках)."""
    out = bytearray()
    for ch in s:
        if ch == '\n':
            out.append(10)
        elif ord(ch) < 128:
            out.append(ord(ch))
        elif ch in _BOOT_CODES:
            out += struct.pack('>H', _BOOT_CODES[ch])
        else:
            raise ValueError('символ %r нельзя записать в строку BOOT.BIN' % ch)
    return bytes(out)


def string_codes(s):
    """Строка -> список кодов SJIS (для подсчёта ширины), ASCII -> через таблицу игры."""
    out = []
    for ch in s:
        if ch == '\n':
            out.append(None)
        elif ord(ch) < 128:
            out.append(ord(ch))
        else:
            out.append(_BOOT_CODES.get(ch, 0x8140))
    return out


encode_cp1251 = encode_string


def decode_string(b):
    """Байты строки BOOT.BIN -> текст (ASCII и известные коды SJIS)."""
    rev = {v: k for k, v in _BOOT_CODES.items()}
    out = []
    i = 0
    while i < len(b):
        c = b[i]
        if c < 0x80:
            out.append(chr(c) if c != 13 else '')
            i += 1
        else:
            code = (c << 8) | (b[i + 1] if i + 1 < len(b) else 0)
            out.append(rev.get(code, '?'))
            i += 2
    return ''.join(out)


def extend_elf(elf, pool):
    """Дописать данные в конец загружаемого сегмента ELF.

    Единственный сегмент PT_LOAD получает filesz = memsz + len(pool)
    (область .bss записывается нулями явно), таблица секций переносится
    в конец файла. Возвращает (новый ELF, виртуальный адрес начала pool)."""
    b = bytearray(elf)
    e_shoff = struct.unpack('<I', b[32:36])[0]
    e_phoff = struct.unpack('<I', b[28:32])[0]
    e_phnum, e_shentsize, e_shnum = struct.unpack('<HHH', b[44:50])
    loads = [i for i in range(e_phnum) if struct.unpack('<I', b[e_phoff + i * 32:e_phoff + i * 32 + 4])[0] == 1]
    if len(loads) != 1:
        raise ValueError('ожидался один сегмент PT_LOAD')
    ph = e_phoff + loads[0] * 32
    p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack('<8I', b[ph:ph + 32])
    sh = bytes(b[e_shoff:e_shoff + e_shentsize * e_shnum]) if e_shnum else b''
    seg_end = p_offset + p_filesz
    body = bytearray(b[:seg_end])
    body += b'\0' * (p_memsz - p_filesz)
    base = p_vaddr + p_memsz
    body += pool
    body += b'\0' * (-len(body) % 16)
    new_filesz = len(body) - p_offset
    new_shoff = len(body)
    body += sh
    body[ph:ph + 32] = struct.pack('<8I', p_type, p_offset, p_vaddr, p_paddr, new_filesz, new_filesz, p_flags, p_align)
    body[32:36] = struct.pack('<I', new_shoff if e_shnum else 0)
    return body, base


# ------------------------------------------------- одиночные строки (по указателям)
DATA_START = 0x27C000      # смещение в файле, с которого начинаются данные программы


def free_string_slot(b, o):
    """Сколько байт занимает строка по смещению o вместе с нулями после неё."""
    j = b.find(b'\0', o)
    while j < len(b) and b[j] == 0:
        j += 1
    return j - o


def find_pointers(b, va, lo=DATA_START):
    """Все выровненные указатели на виртуальный адрес va в области данных."""
    pat = struct.pack('<I', va)
    out = []
    for o in range(lo & ~3, len(b) - 3, 4):
        if b[o:o + 4] == pat:
            out.append(o)
    return out


def find_free_strings(b, lo=0x286000, hi=0x28E000):
    """Английские строки в [lo, hi), на которые есть указатели, но которые не входят
    в тройки (их адреса не стоят перед указателями). -> {смещение: байты}"""
    covered = set()
    for r in find_records(b):
        covered.update(r.str_offs)
    filesz = len(b)
    lo_v, hi_v = o2v(lo), o2v(hi)
    found = {}
    for o in range(DATA_START, filesz - 4, 4):
        p = struct.unpack('<I', b[o:o + 4])[0]
        if not (lo_v <= p < hi_v):
            continue
        so = v2o(p)
        if so in covered or so in found or (b[so - 1] != 0 and so % 4):
            continue
        s = cstr(b, so)
        if len(s) < 2 or len(s) > 200 or s == b'NOT USED':
            continue
        if any(c < 32 or c > 126 for c in s if c not in (10, 13)) or not any(chr(c).isalpha() for c in s):
            continue
        found[so] = s
    return found


# ------------------------------------------------- ссылки на строки из кода
CODE_START = 0x54            # начало сегмента в файле
CODE_END = DATA_START        # код лежит до данных


def code_refs_index(b):
    """Пары lui + addiu/ori/lw/lbu... в коде -> {адрес: [(смещение lui, смещение второй команды, тип)]}.
    тип 'add' - знаковое смещение (addiu/загрузки), 'ori' - беззнаковое."""
    n = (CODE_END - CODE_START) // 4
    words = struct.unpack('<%dI' % n, b[CODE_START:CODE_START + 4 * n])
    refs = {}
    for i, w in enumerate(words):
        if (w >> 26) != 15:
            continue
        rt = (w >> 16) & 31
        hi = w & 0xFFFF
        for j in range(i + 1, min(i + 24, n)):
            w2 = words[j]
            op2 = w2 >> 26
            rs2 = (w2 >> 21) & 31
            if op2 == 15 and ((w2 >> 16) & 31) == rt:
                break
            if rs2 != rt:
                continue
            imm = w2 & 0xFFFF
            if op2 == 13:
                ea = (hi << 16) | imm
                refs.setdefault(ea, []).append((CODE_START + 4 * i, CODE_START + 4 * j, 'ori'))
                break
            if op2 in (9, 32, 33, 35, 36, 37, 40, 41, 43):
                simm = imm - 0x10000 if imm & 0x8000 else imm
                ea = ((hi << 16) + simm) & 0xFFFFFFFF
                refs.setdefault(ea, []).append((CODE_START + 4 * i, CODE_START + 4 * j, 'add'))
                break
            if op2 in (2, 3, 4, 5, 6, 7, 8, 1) or (w2 >> 26) == 0 and (w2 & 63) in (8, 9):
                break
    return refs


def patch_code_ref(b, lui_off, lo_off, kind, new_va):
    """Переписать пару lui/второй команды на новый адрес."""
    w1 = struct.unpack('<I', b[lui_off:lui_off + 4])[0]
    w2 = struct.unpack('<I', b[lo_off:lo_off + 4])[0]
    if kind == 'ori':
        hi, lo = new_va >> 16, new_va & 0xFFFF
    else:
        lo = new_va & 0xFFFF
        hi = ((new_va - (lo - 0x10000 if lo & 0x8000 else lo)) >> 16) & 0xFFFF
    b[lui_off:lui_off + 4] = struct.pack('<I', (w1 & 0xFFFF0000) | hi)
    b[lo_off:lo_off + 4] = struct.pack('<I', (w2 & 0xFFFF0000) | lo)
