"""SSZL: classic LZSS (Okumura) with a 4096-byte ring buffer.

Header: 'SSZL', u32 0, u32 compressed payload size, u32 decompressed size.
Stream: flag byte (LSB first), bit 1 = literal byte, bit 0 = reference
(2 bytes: pos low 8 bits, then (pos high 4 bits << 4) | (length - 3)).
Positions are absolute ring-buffer indices; the ring starts zeroed with
the write pointer at 4078 (N - F).
"""
import struct

N, F, THRESHOLD = 4096, 18, 2
MISMATCH = []          # (прочитано, заявлено) для потоков с хвостом


def decompress(x):
    assert x[:4] == b'SSZL', x[:4]
    csz, dsz = struct.unpack('<II', x[8:16])
    src = x[16:16 + csz]
    out = bytearray()
    ring = bytearray(N)
    r = N - F
    p = 0
    flags = 0
    bits = 0
    while len(out) < dsz:
        if bits == 0:
            flags = src[p]
            p += 1
            bits = 8
        if flags & 1:
            c = src[p]
            p += 1
            out.append(c)
            ring[r] = c
            r = (r + 1) & (N - 1)
        else:
            a, c = src[p], src[p + 1]
            p += 2
            pos = a | ((c & 0xF0) << 4)
            ln = (c & 15) + THRESHOLD + 1
            for k in range(ln):
                if len(out) >= dsz:
                    break
                v = ring[(pos + k) & (N - 1)]
                out.append(v)
                ring[r] = v
                r = (r + 1) & (N - 1)
        flags >>= 1
        bits -= 1
    if p != csz:
        MISMATCH.append((p, csz))
    return bytes(out)


def compress(data, level=2):
    """Compress with the same ring-buffer semantics (greedy longest match).

    level 2 uses a hash chain over the ring for speed; output is always
    decodable by the game's decoder. The ring buffer is zero-initialised,
    so matches may reference zero bytes before the start of the data."""
    n = len(data)
    ring = bytearray(N)
    r = N - F
    out = bytearray()
    # positions in the ring are written sequentially; to find matches we
    # search the logical stream (data) plus the implicit zero prefix.
    # Represent the "history" as data index i -> ring position (r0 + i) & (N-1).
    r0 = N - F
    # hash chains over 3-byte sequences in the data (plus zero prefix handled separately)
    head = {}
    prev = [-1] * (n + 1)

    def insert(i):
        if i + 2 < n:
            key = data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
            prev[i] = head.get(key, -1)
            head[key] = i

    i = 0
    flags_pos = None
    flag_bits = 0
    nflags = 0
    while i < n:
        if nflags == 0:
            flags_pos = len(out)
            out.append(0)
            flag_bits = 0
        best_len = 0
        best_pos = 0
        if i + 2 < n:
            key = data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
            j = head.get(key, -1)
            tries = 0
            maxlen = min(F, n - i)
            while j >= 0 and i - j < N - F and tries < 64:
                # candidate match at data[j..], must lie within the ring window:
                # ring keeps the last N bytes written; bytes data[j..j+len) must
                # all be older than position i, and j >= i - (N - F) keeps the
                # reference inside the live window even after writing F bytes.
                ln = 0
                while ln < maxlen and data[j + ln] == data[i + ln]:
                    ln += 1
                if ln > best_len:
                    best_len = ln
                    best_pos = (r0 + j) & (N - 1)
                    if ln == maxlen:
                        break
                j = prev[j]
                tries += 1
        # zero-run match against the untouched zero area of the ring (start only)
        if best_len < 3 and i < N - F:
            ln = 0
            maxlen = min(F, n - i)
            while ln < maxlen and data[i + ln] == 0:
                ln += 1
            # zero area: ring positions from (r0 + i) .. N-1 are still zero? Only the
            # region not yet overwritten: positions >= r0 + i (mod N) and < N - ... keep it simple:
            if ln >= 3 and r0 + i + ln <= N:
                # reference position r0+i+? must point at zeros: use position 0 .. (N-F-1) region
                # which stays zero until the writer wraps; it is zero while i < N - F... but
                # positions [0, r0) are zero until the writer wraps past N, i.e. while i < F.
                if i < F:
                    best_len = ln
                    best_pos = 0
        if best_len >= THRESHOLD + 1:
            out.append(best_pos & 0xff)
            out.append(((best_pos >> 4) & 0xF0) | (best_len - THRESHOLD - 1))
            for k in range(best_len):
                insert(i + k)
            i += best_len
        else:
            flag_bits |= 1 << nflags
            out.append(data[i])
            insert(i)
            i += 1
        nflags += 1
        if nflags == 8:
            out[flags_pos] = flag_bits
            nflags = 0
    if nflags:
        out[flags_pos] = flag_bits
    hdr = b'SSZL' + struct.pack('<III', 0, len(out), n)
    res = hdr + bytes(out)
    if decompress(res) != data:
        raise RuntimeError('SSZL self-check failed')
    return res
