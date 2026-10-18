"""Сборка игры из папки translation/.

Папка перевода:
  text/**/*.txt            тексты сообщений (=== номер ===) и строки BOOT.BIN (=== адрес ===)
  text/system/psp_messages.txt   системные сообщения PSP (=== имя файла ===)
  fonts/<шрифт>.cyrillic.txt     кириллические глифы для шрифтов font12a12 и font8x8
  manifest.json            код игры, контрольные суммы исходного образа и эталонной сборки

Сборщик берёт файлы игры из образа пользователя, вставляет перевод и
возвращает новые ff2_data.bin, BOOT.BIN и EBOOT.BIN.
"""
import hashlib
import json
import os
import re
import struct

from . import arcv, boot as bootmod, dcg as dcgmod, font as fontmod, gim as gimmod, sszl, text as textmod

DATA = '/PSP_GAME/USRDIR/data/ff2_data.bin'
BOOT = '/PSP_GAME/SYSDIR/BOOT.BIN'
EBOOT = '/PSP_GAME/SYSDIR/EBOOT.BIN'

FONTS = {'font12a12': 'font12a12.cyrillic.txt', 'font8x8': 'font8x8.cyrillic.txt'}
PACK = 'font_pack_sac'
MSG_FILES = ('mesdata_US_ein', 'mesdata_US_gat', 'mesdata_US_wbl')


def sha1(b):
    return hashlib.sha1(b).hexdigest()


class ProjectError(Exception):
    pass


# ------------------------------------------------------------------ чтение папки
def read_keyed(path):
    """Файл с записями '=== ключ ===' -> {ключ: текст}."""
    with open(path, encoding='utf-8-sig') as f:
        data = f.read().replace('\r\n', '\n')
    marks = list(re.finditer(r'^=== (\S+) ===.*$', data, re.M))
    out = {}
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(data)
        body = data[m.end() + 1:end]
        if body.endswith('\n'):
            body = body[:-1]
        out[m.group(1)] = body
    return out


def read_grid(path):
    """Файл участка картинки: '@at X Y' и строки номеров цветов (по 1 hex-цифре на пиксель
    для 4-битных картинок, по 2 - для 8-битных)."""
    x = y = None
    rows = []
    with open(path, encoding='utf-8-sig') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('@at'):
                x, y = (int(v) for v in line.split()[1:3])
                continue
            rows.append([int(ch, 16) for ch in line])
    if x is None:
        raise ValueError('нет строки @at X Y')
    return x, y, rows


def read_glyphs(path):
    """Файл глифов -> {буква: Glyph}."""
    with open(path, encoding='utf-8-sig') as f:
        data = f.read().replace('\r\n', '\n')
    out = {}
    marks = list(re.finditer(r'^=== (\S) === (\d+)$', data, re.M))
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(data)
        lines = [ln for ln in data[m.end() + 1:end].split('\n') if ln.strip() and not ln.startswith('#')]
        out[m.group(1)] = fontmod.glyph_from_text(int(m.group(2)), lines)
    return out


class Project:
    def __init__(self, root):
        self.root = root
        with open(os.path.join(root, 'manifest.json'), encoding='utf-8') as f:
            self.manifest = json.load(f)
        self.messages = {}      # номер -> текст
        self.boot_strings = {}  # адрес тройки (int) -> текст
        self.boot_free = {}     # (вид, адрес строки) -> текст; вид 's' - шрифт игры, 'u' - UTF-8
        self.system = {}        # имя файла -> текст
        self.sources = {}       # номер/адрес -> файл (для сообщений об ошибках)
        tdir = os.path.join(root, 'text')
        for dp, _, fns in os.walk(tdir):
            for fn in sorted(fns):
                if not fn.endswith('.txt'):
                    continue
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, root).replace(os.sep, '/')
                items = read_keyed(p)
                if fn == 'psp_messages.txt':
                    self.system.update(items)
                elif fn.startswith('boot_'):
                    for k, v in items.items():
                        if k[:2] in ('s:', 'u:'):
                            try:
                                key = (k[0], int(k[2:], 16))
                            except ValueError:
                                raise ProjectError('%s: плохой ключ записи %r' % (rel, k))
                            if key in self.boot_free:
                                raise ProjectError('%s: запись %s уже есть в %s' % (rel, k, self.sources[('f',) + key]))
                            self.boot_free[key] = v
                            self.sources[('f',) + key] = rel
                            continue
                        try:
                            addr = int(k, 16)
                        except ValueError:
                            raise ProjectError('%s: плохой ключ записи %r' % (rel, k))
                        if addr in self.boot_strings:
                            raise ProjectError('%s: запись %s уже есть в %s' % (rel, k, self.sources[('b', addr)]))
                        self.boot_strings[addr] = v
                        self.sources[('b', addr)] = rel
                else:
                    for k, v in items.items():
                        if not k.isdigit():
                            raise ProjectError('%s: плохой номер записи %r' % (rel, k))
                        n = int(k)
                        if n in self.messages:
                            raise ProjectError('%s: запись %d уже есть в %s' % (rel, n, self.sources[('m', n)]))
                        self.messages[n] = v
                        self.sources[('m', n)] = rel
        self.glyphs = {}
        for fname, gfile in FONTS.items():
            p = os.path.join(root, 'fonts', gfile)
            if os.path.exists(p):
                self.glyphs[fname] = read_glyphs(p)


# ------------------------------------------------------------------ сборка
class Builder:
    def __init__(self, project, data, boot, warn):
        self.p = project
        self.data = data
        self.boot = boot
        self.warn = warn
        self.ents = arcv.parse(data)
        self.changed = {}
        self.pool_mode = 'auto'      # auto | none | all (для отладки)

    # -- тексты сообщений
    def build_messages(self):
        pack = arcv.get(self.data, self.ents, PACK)
        pf = arcv.files(pack)
        ein, gat, wbl = (self._unpack(pf[n]) for n in MSG_FILES)
        dictionary = textmod.parse_dict(gat)
        orig = [textmod.expand(m, dictionary) for m in textmod.parse_messages(ein, wbl)]
        msgs = []
        for i, o in enumerate(orig):
            t = self.p.messages.get(i)
            if t is None:
                msgs.append(o if o.endswith(bytes([textmod.END])) else o + bytes([textmod.END]))
                continue
            where = '%s, запись "=== %d ===": ' % (self.p.sources[('m', i)], i)
            try:
                msgs.append(textmod.encode(t, where))
            except textmod.TextError as e:
                raise ProjectError(str(e))
        # заглушки оригинала (NOT USED, DUMMY, пустые) переводить не нужно
        missing = [i for i in range(len(orig)) if i not in self.p.messages
                   and re.search('[A-Za-z]{2,}', textmod.decode(orig[i]).replace('NOT USED', '').replace('DUMMY', ''))]
        if missing:
            self.warn('не переведено сообщений: %d (останутся английскими)' % len(missing))
        extra = [i for i in self.p.messages if i >= len(orig)]
        if extra:
            raise ProjectError('в переводе есть записи с номерами больше %d: %s' % (len(orig) - 1, extra[:5]))
        try:
            ein2, gat2, wbl2, count = textmod.pack_with_dictionary(msgs)
        except textmod.TextError as e:
            raise ProjectError(str(e))
        self.dict_count = count
        return ein2, gat2, wbl2

    @staticmethod
    def _unpack(x):
        return sszl.decompress(x) if x[:4] == b'SSZL' else x

    # -- шрифты
    def build_font(self, name, raw):
        glyphs = self.p.glyphs.get(name)
        if not glyphs:
            return None
        f = fontmod.Font(self._unpack(raw))
        up = dict(zip(textmod.CYR_UPPER, bootmod.CYR_SJIS_UPPER))
        lo = dict(zip(textmod.CYR_LOWER, bootmod.CYR_SJIS_LOWER))
        for ch, g in glyphs.items():
            code = up.get(ch) or lo.get(ch)
            if code is None:
                raise ProjectError('fonts/%s: лишний символ %r' % (FONTS[name], ch))
            if g.height != f.height:
                raise ProjectError('fonts/%s: глиф %r высотой %d, а шрифт %d' % (FONTS[name], ch, g.height, f.height))
            f.put(code, g)
        missing = [c for c in textmod.CYR_UPPER + textmod.CYR_LOWER if c not in glyphs]
        if missing:
            self.warn('в шрифте %s нет букв %s' % (name, ''.join(missing)))
        out = f.save()
        return sszl.compress(out) if raw[:4] == b'SSZL' else out

    # -- картинки: сетки translation/graphics/<архив>/<имя>.txt накладываются на GIM
    def build_graphic(self, container, name, raw):
        rel = os.path.join('graphics', container, name + '.txt') if container else os.path.join('graphics', name + '.txt')
        path = os.path.join(self.p.root, rel)
        if not os.path.exists(path):
            return None
        plain = self._unpack(raw)
        try:
            img = dcgmod.Tiles(plain) if name.endswith('_dcg') else gimmod.Gim(plain)
            x, y, rows = read_grid(path)
            img.blit(x, y, rows)
            out = img.save()
        except ValueError as e:
            raise ProjectError('%s: %s' % (rel.replace(os.sep, '/'), e))
        return sszl.compress(out) if raw[:4] == b'SSZL' else out

    # -- системные сообщения
    def build_system(self, name, raw):
        t = self.p.system.get(name)
        if t is None:
            return None
        return t.replace('\n', '\r\n').encode('utf-8') + b'\0'

    # -- архив
    def build_archive(self):
        ein, gat, wbl = self.build_messages()
        replace = {}
        for e in self.ents:
            x = self.data[e.offset:e.offset + e.size]
            new = None
            if e.name in FONTS:
                new = self.build_font(e.name, x)
            elif e.name.endswith(('_jim', '_dcg')):
                new = self.build_graphic('', e.name, x)
            elif e.name == 'mesdata_US_ein':
                new = ein
            elif e.name.endswith('_US_wxt'):
                new = self.build_system(e.name, x)
            elif arcv.is_arcv(x):
                sub = {}
                for s in arcv.parse(x):
                    y = x[s.offset:s.offset + s.size]
                    if s.name in FONTS:
                        z = self.build_font(s.name, y)
                    elif s.name.endswith(('_jim', '_dcg')):
                        z = self.build_graphic(e.name, s.name, y)
                    elif s.name == 'mesdata_US_ein':
                        z = ein
                    elif s.name == 'mesdata_US_gat':
                        z = sszl.compress(gat) if y[:4] == b'SSZL' else gat
                    elif s.name == 'mesdata_US_wbl':
                        z = wbl
                    else:
                        z = None
                    if z is not None and z != y:
                        sub[s.name] = z
                if sub:
                    new = arcv.build(x, sub, align=1)
            if new is not None and new != x:
                replace[e.name] = new
        self.changed = replace
        total = len(self.data)
        try:
            return arcv.build(self.data, replace, align=2048, total=total)
        except OverflowError:
            return arcv.build(self.data, replace, align=2048)

    # -- BOOT.BIN
    def build_boot(self):
        b = bytearray(self.boot)
        if b[:4] != b'\x7fELF':
            raise ProjectError('BOOT.BIN не является программой ELF')
        bootmod.patch_tables(b, textmod.CYR_CODES, self.dict_count)
        recs = bootmod.find_records(self.boot)
        by_addr = {r.ptr_off: r for r in recs}
        pool = bytearray()
        pool_refs = []          # (смещение указателя, смещение в пуле)
        untranslated = 0
        for addr, t in self.p.boot_strings.items():
            r = by_addr.get(addr)
            if r is None:
                raise ProjectError('%s: записи %06x нет в BOOT.BIN этого образа' % (self.p.sources[('b', addr)], addr))
            try:
                s = bootmod.encode_string(t)
            except ValueError as e:
                raise ProjectError('%s, запись %06x: %s' % (self.p.sources[('b', addr)], addr, e))
            if s == r.strs[0]:
                continue
            if len(s) + 1 <= r.slot[0] and self.pool_mode != 'all':
                o = r.str_offs[0]
                b[o:o + r.slot[0]] = s + b'\0' * (r.slot[0] - len(s))
            elif self.pool_mode == 'none':
                self.warn('строка %06x не помещается на место, пропущена' % addr)
            else:
                pool_refs.append((r.ptr_off, len(pool)))
                pool += s + b'\0'
                pool += b'\0' * (-len(pool) % 4)
        for (kind, off), t in self.p.boot_free.items():
            where = '%s, запись %s:%06x' % (self.p.sources[('f', kind, off)], kind, off)
            if off >= len(self.boot) or (self.boot[off - 1] != 0 and off % 4):
                raise ProjectError('%s: по этому адресу нет строки' % where)
            orig = bootmod.cstr(self.boot, off)
            try:
                s = bootmod.encode_string(t) if kind == 's' else t.replace('\n', '\r\n').encode('utf-8')
            except ValueError as e:
                raise ProjectError('%s: %s' % (where, e))
            if s == orig:
                continue
            slot = bootmod.free_string_slot(self.boot, off)
            if len(s) + 1 <= slot:
                b[off:off + slot] = s + b'\0' * (slot - len(s))
            else:
                ptrs = bootmod.find_pointers(self.boot, bootmod.o2v(off))
                if not ptrs:
                    raise ProjectError('%s: строка длиннее места (%d > %d байт), а указателей на неё не найдено' % (where, len(s) + 1, slot))
                for po in ptrs:
                    pool_refs.append((po, len(pool)))
                pool += s + b'\0'
                pool += b'\0' * (-len(pool) % 4)
        for r in recs:
            # окна-тройки, наложившиеся на переведённую многоязычную запись (DE/FR/IT/ES), не считаем
            if (r.ptr_off - 4) in self.p.boot_strings or (r.ptr_off - 8) in self.p.boot_strings:
                continue
            if r.ptr_off not in self.p.boot_strings and re.search(rb'[A-Za-z]{2,}', r.strs[0].replace(b'NOT USED', b'')):
                untranslated += 1
        if untranslated:
            self.warn('не переведено строк BOOT.BIN: %d' % untranslated)
        if pool:
            b, base = bootmod.extend_elf(b, bytes(pool))
            for ptr_off, po in pool_refs:
                b[ptr_off:ptr_off + 4] = struct.pack('<I', base + po)
        self.pool_size = len(pool)
        return bytes(b)
