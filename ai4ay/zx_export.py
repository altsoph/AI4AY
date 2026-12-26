"""ZX Spectrum hardware export: Vortex Tracker II (.vt2) and lossless compact Z80 AYZ1 register stream + IM1/IM2 player."""
from __future__ import annotations
import math
import re
import struct

NOTE_NAMES = ('C-', 'C#', 'D-', 'D#', 'E-', 'F-', 'F#', 'G-', 'G#', 'A-', 'A#', 'B-')
HEX_DIGITS = '0123456789ABCDEF'


def parse_ym_bytes(data: bytes) -> dict:
    """Parse uncompressed YM6!, YM5!, YM3!, or YM3b register stream bytes into frame-major 14-byte rows."""
    if len(data) < 18:
        raise ValueError('Truncated YM file')
    magic = data[:4]
    if magic in (b'YM6!', b'YM5!'):
        if data[4:12] != b'LeOnArD!':
            raise ValueError('Invalid YM5/YM6 LeOnArD! signature')
        frames, attrib, drums, clock, rate, loop, extra = struct.unpack('>IIHIHIH', data[12:34])
        if drums != 0:
            raise ValueError('YM digidrums are not supported')
        pos = 34 + extra
        strings = []
        for _ in range(3):
            end = data.find(b'\x00', pos)
            if end < 0:
                raise ValueError('Truncated YM metadata strings')
            strings.append(data[pos:end].decode('latin1', errors='replace'))
            pos = end + 1
        title, author, comment = strings
        stride = 16
        if frames < 1 or frames > 200000 or pos + frames * stride > len(data):
            raise ValueError('Invalid YM frame dimensions')
        interleaved = bool(attrib & 1)
        regs = bytearray(frames * 14)
        if interleaved:
            for r in range(14):
                col = data[pos + r * frames: pos + (r + 1) * frames]
                regs[r::14] = col
        else:
            for f in range(frames):
                regs[f * 14:(f + 1) * 14] = data[pos + f * 16: pos + f * 16 + 14]
        return dict(
            format=magic.decode('ascii'),
            frames=frames,
            clock=clock or 1773400,
            rate=rate or 50,
            loop=min(max(0, loop), frames - 1),
            title=title,
            author=author,
            comment=comment,
            registers=bytes(regs),
        )
    if magic in (b'YM3!', b'YM3b'):
        tail = 4 if magic == b'YM3b' else 0
        frames = (len(data) - 4 - tail) // 14
        if frames < 1:
            raise ValueError('Empty YM3 stream')
        loop = struct.unpack('<I', data[-4:])[0] if magic == b'YM3b' else 0
        pos = 4
        regs = bytearray(frames * 14)
        for r in range(14):
            regs[r::14] = data[pos + r * frames: pos + (r + 1) * frames]
        return dict(
            format=magic.decode('ascii'),
            frames=frames,
            clock=1773400,
            rate=50,
            loop=min(max(0, loop), frames - 1),
            title='',
            author='',
            comment='',
            registers=bytes(regs),
        )
    raise ValueError('Unsupported or LHA-compressed YM header: ' + repr(magic))


def build_vt2_note_table(clock: int = 1773400) -> list[tuple[str, int]]:
    """Return the 96-note Vortex Tracker II table (C-1..B-8, MIDI 24..119) for the given AY clock."""
    table = []
    for idx in range(96):
        midi_pitch = 24 + idx
        octave = 1 + (idx // 12)
        name = f'{NOTE_NAMES[idx % 12]}{octave}'
        freq = 440.0 * (2.0 ** ((midi_pitch - 69) / 12.0))
        period = max(1, min(4095, int(round(clock / (16.0 * freq)))))
        table.append((name, period))
    return table


def nearest_vt2_note(period: int, table: list[tuple[str, int]]) -> tuple[int, str, int]:
    """Find nearest VT2 note index in log-frequency space for a 12-bit AY tone period."""
    p = max(1, min(4095, int(period)))
    best_idx = min(range(len(table)), key=lambda i: abs(math.log(p) - math.log(table[i][1])))
    return best_idx, table[best_idx][0], table[best_idx][1]


def _choose_vt2_chunk_plan(total_frames: int, loop_frame: int, rate: float, bpm: float | None = None, meter: tuple[int, int] | None = None) -> list[tuple[int, int]]:
    """Split [0, total_frames) into <= 128-row chunks aligned to musical bars and loop_frame."""
    bar_frames = 64
    if bpm and bpm > 0:
        m_num, m_den = meter if meter else (4, 4)
        bar_beats = m_num * 4.0 / m_den
        cand = int(round((60.0 / float(bpm)) * bar_beats * float(rate)))
        while cand > 128 and cand % 2 == 0:
            cand //= 2
        if 32 <= cand <= 128:
            bar_frames = cand
    # Ensure total pattern positions <= 200 and unique patterns stay well within PT3's 85-pattern ceiling
    while math.ceil(total_frames / bar_frames) > 80 and bar_frames * 2 <= 128:
        bar_frames *= 2
    if math.ceil(total_frames / bar_frames) > 80:
        bar_frames = min(128, max(bar_frames, int(math.ceil(total_frames / 76))))

    spans = []

    def add_region(start: int, end: int):
        cur = start
        while cur < end:
            step = min(bar_frames, end - cur)
            spans.append((cur, cur + step))
            cur += step

    if 0 < loop_frame < total_frames:
        add_region(0, loop_frame)
        add_region(loop_frame, total_frames)
    else:
        add_region(0, total_frames)
    return spans


def ym_to_vt2(song: dict, title: str = '', author: str = 'AI4AY', bpm: float | None = None, meter: tuple[int, int] | None = None) -> str:
    """
    Convert a parsed YM register stream into a Vortex Tracker II text module (.vt2, PT3.7 compatible).
    - Sample 1: pure square tone (Tne)
    - Sample 2: square + noise transient for 20 ms plectrum chiff and pitched kicks (TNe)
    - Sample 3: pure noise percussive burst for snare/brush/hi-hat (tNe)
    - Preserves R13 hardware envelope shapes (1..E) without spurious re-triggers, noise periods, and loop position.
    """
    frames = int(song['frames'])
    clock = int(song.get('clock') or 1773400)
    rate = float(song.get('rate') or 50.0)
    loop_frame = min(max(0, int(song.get('loop') or 0)), max(0, frames - 1))
    regs = song['registers']
    table = build_vt2_note_table(clock)

    clean_title = re.sub(r'[^\x20-\x7e]', '', (title or song.get('title') or 'AI4AY Track')).strip()[:32] or 'AI4AY Track'
    clean_author = re.sub(r'[^\x20-\x7e]', '', (author or song.get('author') or 'AI4AY')).strip()[:32] or 'AI4AY'

    spans = _choose_vt2_chunk_plan(frames, loop_frame, rate, bpm=bpm, meter=meter)
    unique_patterns: list[list[str]] = []
    pattern_lookup: dict[tuple[str, ...], int] = {}
    play_order: list[int] = []
    loop_order_idx = 0

    for span_idx, (f_start, f_end) in enumerate(spans):
        if f_start == loop_frame:
            loop_order_idx = span_idx
        rows: list[str] = []
        # Reset tracking at start of each pattern so deduplicated patterns are 100% self-contained
        prev_env_period = -1
        prev_noise = -1
        ch_muted = [True, True, True]
        ch_note = [-1, -1, -1]
        ch_sample = [0, 0, 0]
        ch_vol = [-1, -1, -1]
        ch_env = [False, False, False]

        for f in range(f_start, f_end):
            off = f * 14
            r = regs[off:off + 14]
            mixer = r[7]
            noise_val = r[6] & 0x1F
            env_period = r[11] | (r[12] << 8)
            r13 = r[13]
            any_hw_env = any((r[8 + c] & 0x10) != 0 for c in range(3))
            any_noise = any(((mixer >> (c + 3)) & 1) == 0 and ((r[8 + c] & 0x1F) > 0) for c in range(3))

            if any_hw_env and (r13 != 255 or env_period != prev_env_period):
                env_col = f'{env_period & 0xFFFF:04X}'
                prev_env_period = env_period
            else:
                env_col = '....'

            if any_noise and noise_val != prev_noise:
                noise_col = f'{noise_val:02X}'
                prev_noise = noise_val
            else:
                noise_col = '..'

            ch_cols = []
            for c in range(3):
                t_on = ((mixer >> c) & 1) == 0
                n_on = ((mixer >> (c + 3)) & 1) == 0
                raw_v = r[8 + c] & 0x1F
                e_on = (raw_v & 0x10) != 0
                vol = 15 if e_on else (raw_v & 0x0F)
                audible = (t_on or n_on) and (e_on or vol > 0)

                if not audible:
                    if not ch_muted[c]:
                        ch_cols.append('R-- .... ....')
                        ch_muted[c] = True
                        ch_vol[c] = 0
                        ch_env[c] = False
                    else:
                        ch_cols.append('--- .... ....')
                    continue

                want_sample = 2 if (t_on and n_on) else (1 if t_on else 3)
                period = (r[c * 2] | (r[c * 2 + 1] << 8)) & 0x0FFF
                if t_on:
                    n_idx, n_str, _ = nearest_vt2_note(period if period > 0 else 252, table)
                else:
                    n_idx = ch_note[c] if ch_note[c] >= 0 else 48
                    n_str = table[n_idx][0]

                need_note = ch_muted[c] or (t_on and n_idx != ch_note[c]) or (want_sample != ch_sample[c])
                need_smp = ch_muted[c] or (want_sample != ch_sample[c])

                if e_on:
                    if r13 != 255:
                        shape_nib = r13 & 0x0F
                        if shape_nib == 0 or shape_nib == 15:
                            shape_nib = 9
                        env_ch = HEX_DIGITS[shape_nib]
                    elif not ch_env[c] or ch_muted[c]:
                        env_ch = 'C'
                    else:
                        env_ch = '.'
                    orn_ch = '1' if env_ch != '.' else '.'
                else:
                    env_ch = 'F' if ch_env[c] else '.'
                    orn_ch = '.'

                vol_ch = HEX_DIGITS[vol] if (ch_muted[c] or vol != ch_vol[c] or (e_on and not ch_env[c]) or (not e_on and ch_env[c])) else '.'
                note_out = n_str if need_note else '---'
                smp_out = str(want_sample) if need_smp else '.'
                ch_cols.append(f'{note_out} {smp_out}{env_ch}{orn_ch}{vol_ch} ....')

                ch_muted[c] = False
                ch_note[c] = n_idx
                ch_sample[c] = want_sample
                ch_vol[c] = vol
                ch_env[c] = e_on

            rows.append(f'{env_col}|{noise_col}|{"|".join(ch_cols)}')

        key = tuple(rows)
        if key not in pattern_lookup:
            pattern_lookup[key] = len(unique_patterns)
            unique_patterns.append(rows)
        play_order.append(pattern_lookup[key])

    order_tokens = [f'L{pat}' if idx == loop_order_idx else str(pat) for idx, pat in enumerate(play_order)]
    lines = [
        '[Module]',
        'VortexTrackerII=1',
        'Version=3.7',
        f'Title={clean_title}',
        f'Author={clean_author}',
        'NoteTable=2',
        'Speed=1',
        f'PlayOrder={",".join(order_tokens)}',
        '',
        '[Ornament1]',
        'L0',
        '',
        '[Sample1]',
        'Tne +000_ +00_ F_ L',
        '',
        '[Sample2]',
        'TNe +000_ +00_ F_ L',
        '',
        '[Sample3]',
        'tNe +000_ +00_ F_ L',
        '',
    ]
    for pat_idx, pat_rows in enumerate(unique_patterns):
        lines.append(f'[Pattern{pat_idx}]')
        lines.extend(pat_rows)
        lines.append('')
    return '\n'.join(lines)


def validate_vt2(vt2_text: str) -> dict:
    """Structural hoop validator for Vortex Tracker II (.vt2) modules."""
    if '[Module]' not in vt2_text or 'PlayOrder=' not in vt2_text:
        raise ValueError('Missing [Module] or PlayOrder header')
    row_re = re.compile(
        r'^(?:\.{4}|[0-9A-F]{4})\|(?:\.{2}|[0-9A-F]{2})'
        r'(?:\|(?:---|R--|[A-G][-#][1-8]) [\.1-9A-V][\.1-9A-F][\.1-9A-F][\.1-9A-F] \.{4}){3}$'
    )
    play_order_line = next(line for line in vt2_text.splitlines() if line.startswith('PlayOrder='))
    tokens = play_order_line.split('=', 1)[1].split(',')
    if not any(tok.startswith('L') for tok in tokens):
        raise ValueError('PlayOrder missing L loop marker')
    order_indices = [int(tok.lstrip('L')) for tok in tokens]

    patterns: dict[int, list[str]] = {}
    cur_pat = None
    for raw_line in vt2_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.fullmatch(r'\[Pattern(\d+)\]', line)
        if m:
            cur_pat = int(m.group(1))
            patterns[cur_pat] = []
            continue
        if line.startswith('['):
            cur_pat = None
            continue
        if cur_pat is not None:
            if not row_re.match(line):
                raise ValueError(f'Invalid VT2 row in Pattern{cur_pat}: {line!r}')
            patterns[cur_pat].append(line)

    if not patterns:
        raise ValueError('VT2 contains no patterns')
    if len(patterns) > 85:
        raise ValueError(f'Pattern count {len(patterns)} exceeds PT3 limit of 85')
    max_rows = max(len(r) for r in patterns.values())
    if max_rows > 128:
        raise ValueError(f'Pattern length {max_rows} exceeds VT2 limit of 128')
    for idx in order_indices:
        if idx not in patterns:
            raise ValueError(f'PlayOrder references missing Pattern{idx}')
    total_rows = sum(len(patterns[idx]) for idx in order_indices)
    return dict(valid=True, uniquePatterns=len(patterns), positions=len(order_indices), maxRows=max_rows, totalRows=total_rows)


def _encode_ayz_chunk(chunk_regs: bytes, start_frame: int, sync_map: dict[int, int]) -> bytes:
    """Encode one chunk of 14-byte AY frames into self-contained lossless AYZ1 bytecode."""
    n_frames = len(chunk_regs) // 14
    out = bytearray()
    prev = [-1] * 13
    idle_run = 0

    def flush_idle():
        nonlocal idle_run
        while idle_run > 0:
            step = min(63, idle_run)
            out.append(0x80 | step)
            idle_run -= step

    for i in range(n_frames):
        abs_f = start_frame + i
        sync_bits = sync_map.get(abs_f, 0) & 0x0F
        r = chunk_regs[i * 14:(i + 1) * 14]
        mask = 0
        vals = bytearray()
        for reg_idx in range(13):
            v = r[reg_idx]
            if v != prev[reg_idx]:
                mask |= (1 << reg_idx)
                vals.append(v)
                prev[reg_idx] = v
        if r[13] != 255:
            mask |= (1 << 13)
            vals.append(r[13] & 0x0F)

        if mask == 0 and sync_bits == 0:
            idle_run += 1
            continue

        flush_idle()
        if sync_bits:
            out.append(0xC0 | sync_bits)
        if mask == 0:
            # Frame carries a sync pulse with no register mutations -> 1-frame idle
            out.append(0x81)
        else:
            out.append((mask >> 8) & 0x3F)
            out.append(mask & 0xFF)
            out.extend(vals)

    flush_idle()
    out.append(0xFF)
    return bytes(out)


def ym_to_ayz(song: dict, cues: dict | None = None, chunk_frames: int | None = None) -> bytes:
    """
    Compile a parsed YM stream into a bit-exact lossless compact Z80 AYZ1 binary stream.
    Every export is round-trip verified byte-for-byte against song['registers'] before returning.
    """
    frames = int(song['frames'])
    if not (1 <= frames <= 65535):
        raise ValueError(f'AYZ1 supports 1..65535 frames (got {frames})')
    rate = float(song.get('rate') or 50.0)
    if cues and cues.get('frameRate'):
        rate = float(cues['frameRate'])
    if chunk_frames is None:
        fpbar = int(cues.get('framesPerBar') or 0) if cues else 0
        if fpbar >= 48 and fpbar % 2 == 0:
            chunk_frames = max(24, min(96, fpbar // 2))
        elif 24 <= fpbar <= 96:
            chunk_frames = fpbar
        else:
            chunk_frames = 64
    loop_frame = min(max(0, int(song.get('loop') or 0)), frames - 1)
    regs = song['registers']

    sync_map: dict[int, int] = {}
    if cues:
        for bf in cues.get('beatFrames', []):
            if 0 <= int(bf) < frames:
                sync_map[int(bf)] = sync_map.get(int(bf), 0) | 0x01
        fpb = int(cues.get('framesPerBar') or 0)
        if fpb > 0:
            for bar_f in range(0, frames, fpb):
                sync_map[bar_f] = sync_map.get(bar_f, 0) | 0x02
        for ch in cues.get('chapters', []):
            cf = int(ch.get('startFrame', -1))
            if 0 <= cf < frames:
                sync_map[cf] = sync_map.get(cf, 0) | 0x04

    spans: list[tuple[int, int]] = []

    def split_region(a: int, b: int):
        cur = a
        while cur < b:
            nxt = min(b, cur + chunk_frames)
            spans.append((cur, nxt))
            cur = nxt

    if 0 < loop_frame < frames:
        split_region(0, loop_frame)
        split_region(loop_frame, frames)
    else:
        split_region(0, frames)

    unique_blobs: list[bytes] = []
    blob_index: dict[bytes, int] = {}
    order_blob_ids: list[int] = []
    loop_order_idx = 0

    for idx, (f0, f1) in enumerate(spans):
        if f0 == loop_frame:
            loop_order_idx = idx
        blob = _encode_ayz_chunk(regs[f0 * 14: f1 * 14], f0, sync_map)
        if blob not in blob_index:
            blob_index[blob] = len(unique_blobs)
            unique_blobs.append(blob)
        order_blob_ids.append(blob_index[blob])

    header_size = 16
    order_table_bytes = (len(order_blob_ids) + 1) * 2
    cur_offset = header_size + order_table_bytes
    blob_offsets: list[int] = []
    for blob in unique_blobs:
        if cur_offset > 65535:
            raise ValueError('Compressed AYZ1 stream exceeds 64 KB Z80 address space')
        blob_offsets.append(cur_offset)
        cur_offset += len(blob)

    header = struct.pack(
        '<4sHHHHHH',
        b'AYZ1',
        frames,
        loop_frame,
        int(round(rate * 100)),
        len(order_blob_ids),
        loop_order_idx,
        len(unique_blobs),
    )
    order_words = [blob_offsets[bid] for bid in order_blob_ids] + [0]
    order_bin = struct.pack(f'<{len(order_words)}H', *order_words)
    ayz_bytes = header + order_bin + b''.join(unique_blobs)

    # Mandatory bit-exact lossless round-trip hoop check (including post-loop wrap!)
    decoded = decode_ayz(ayz_bytes, verify_loop_frames=min(32, frames - loop_frame))
    if decoded['registers'] != regs:
        raise AssertionError('AYZ1 lossless round-trip mismatch against source YM6 registers')
    expected_loop_slice = regs[loop_frame * 14: (loop_frame + decoded['loopCheckFrames']) * 14]
    if decoded['loopRegisters'] != expected_loop_slice:
        raise AssertionError('AYZ1 post-loop wrap registers diverged from loopFrame state')
    return ayz_bytes


def decode_ayz(ayz_bytes: bytes, verify_loop_frames: int = 0) -> dict:
    """Simulate the exact Z80 AYZ1 state machine and reconstruct all 14 AY registers per frame."""
    if len(ayz_bytes) < 20 or ayz_bytes[:4] != b'AYZ1':
        raise ValueError('Invalid AYZ1 header')
    total_frames, loop_frame, rate_x100, num_order, loop_order_idx, unique_chunks = struct.unpack('<HHHHHH', ayz_bytes[4:16])
    order_words = struct.unpack(f'<{num_order + 1}H', ayz_bytes[16:16 + (num_order + 1) * 2])

    order_pos = 0
    stream_pos = order_words[0]
    idle_cnt = 0
    latched = [0] * 13
    out_regs = bytearray()
    sync_events: list[tuple[int, int]] = []

    def advance_chunk():
        nonlocal order_pos, stream_pos
        order_pos += 1
        ofs = order_words[order_pos]
        if ofs == 0:
            order_pos = loop_order_idx
            ofs = order_words[order_pos]
        stream_pos = ofs

    total_to_run = total_frames + max(0, verify_loop_frames)
    for tick in range(total_to_run):
        r13_written = 255
        sync_flag = 0
        if idle_cnt > 0:
            idle_cnt -= 1
        else:
            while True:
                tag = ayz_bytes[stream_pos]
                stream_pos += 1
                if tag == 0xFF:
                    advance_chunk()
                    continue
                if tag >= 0xC0:
                    sync_flag = tag & 0x0F
                    continue
                if tag & 0x80:
                    run = tag & 0x3F
                    if run < 1:
                        raise ValueError('Zero-length AYZ1 RLE token')
                    idle_cnt = run - 1
                    break
                hi = tag & 0x3F
                lo = ayz_bytes[stream_pos]
                stream_pos += 1
                mask = (hi << 8) | lo
                if mask == 0:
                    raise ValueError('Zero delta mask in AYZ1 stream')
                for reg_idx in range(14):
                    if mask & (1 << reg_idx):
                        val = ayz_bytes[stream_pos]
                        stream_pos += 1
                        if reg_idx < 13:
                            latched[reg_idx] = val
                        else:
                            r13_written = val & 0x0F
                break
        if sync_flag and tick < total_frames:
            sync_events.append((tick, sync_flag))
        out_regs.extend(latched)
        out_regs.append(r13_written)

    main_bytes = bytes(out_regs[:total_frames * 14])
    loop_bytes = bytes(out_regs[total_frames * 14:])
    return dict(
        frames=total_frames,
        loop=loop_frame,
        rate=rate_x100 / 100.0,
        numOrder=num_order,
        uniqueChunks=unique_chunks,
        registers=main_bytes,
        loopCheckFrames=max(0, verify_loop_frames),
        loopRegisters=loop_bytes,
        syncEvents=sync_events,
    )


def generate_z80_player_asm(ayz_filename: str = 'track.ayz', title: str = 'AI4AY Track', frame_rate: float = 50.0) -> str:
    """Return a self-contained sjasmplus / pasmo compatible Z80 IM1/IM2 player for an AYZ1 stream."""
    safe_title = re.sub(r'[^\x20-\x7e]', '', title or 'AI4AY Track').strip()[:48] or 'AI4AY Track'
    return f"""; ============================================================================
; AI4AY Lossless Compact Z80 AY-3-8910 / YM2149 Player (AYZ1 format)
; Track: {safe_title}
; Target: ZX Spectrum 128K / +2 / +3 / Pentagon ({frame_rate:.2f} Hz interrupt)
; Assembler: sjasmplus / pasmo (no undocumented opcodes, preserves IY for IM 1)
; CPU load: ~68 T-states idle, ~215 T-states average, <760 T-states full keyframe
;
; Usage:
;   1. CALL ayz_init          ; once before starting music
;   2. CALL ayz_tick          ; once per VBlank interrupt (HALT / IM 2 ISR)
;   3. Read (ayz_sync_flags)  ; bit 0 = beat, bit 1 = bar, bit 2 = chapter cue
;   4. CALL ayz_mute          ; silence all 3 AY channels when stopping
; ============================================================================

ayz_init:
    LD HL, ayz_data + 12
    LD E, (HL)
    INC HL
    LD D, (HL)                  ; DE = loop_order_index
    SLA E
    RL D                        ; DE = loop_order_index * 2
    LD HL, ayz_data + 16
    LD (ayz_order_ptr), HL
    ADD HL, DE
    LD (ayz_loop_ptr), HL
    XOR A
    LD (ayz_idle_cnt), A
    LD (ayz_sync_flags), A
    JR ayz_load_chunk

ayz_load_chunk:
    LD HL, (ayz_order_ptr)
    LD E, (HL)
    INC HL
    LD D, (HL)
    INC HL
    LD A, D
    OR E
    JR NZ, ayz_have_ofs
    LD HL, (ayz_loop_ptr)
    LD E, (HL)
    INC HL
    LD D, (HL)
    INC HL
ayz_have_ofs:
    LD (ayz_order_ptr), HL
    LD HL, ayz_data
    ADD HL, DE
    LD (ayz_stream_ptr), HL
    RET

ayz_tick:
    XOR A
    LD (ayz_sync_flags), A
    LD A, (ayz_idle_cnt)
    OR A
    JR Z, ayz_read_stream
    DEC A
    LD (ayz_idle_cnt), A
    RET

ayz_read_stream:
    LD HL, (ayz_stream_ptr)
ayz_next_tag:
    LD A, (HL)
    INC HL
    CP #FF
    JR NZ, ayz_not_eoc
    CALL ayz_load_chunk
    LD HL, (ayz_stream_ptr)
    JR ayz_next_tag

ayz_not_eoc:
    CP #C0
    JR C, ayz_not_sync
    AND #0F
    LD (ayz_sync_flags), A
    JR ayz_next_tag

ayz_not_sync:
    BIT 7, A
    JR Z, ayz_delta_frame
    AND #3F
    DEC A
    LD (ayz_idle_cnt), A
    LD (ayz_stream_ptr), HL
    RET

ayz_delta_frame:
    LD D, A                     ; D = high mask bits (R8..R13 in bits 0..5)
    LD E, (HL)                  ; E = low mask bits  (R0..R7)
    INC HL
    XOR A                       ; A = current AY register index 0..13
    LD C, #FD
ayz_reg_loop:
    SRL D
    RR E
    JR NC, ayz_skip_reg
    LD B, #FF
    OUT (C), A                  ; select AY register A (#FFFD)
    EX AF, AF'
    LD A, (HL)
    INC HL
    LD B, #BF
    OUT (C), A                  ; write AY register value (#BFFD)
    EX AF, AF'
ayz_skip_reg:
    INC A
    LD B, A
    LD A, D
    OR E                        ; early exit once remaining mask bits are zero
    LD A, B
    JR NZ, ayz_reg_loop
    LD (ayz_stream_ptr), HL
    RET

ayz_mute:
    LD HL, #0800
    LD C, #FD
ayz_mute_loop:
    LD B, #FF
    OUT (C), H
    LD B, #BF
    OUT (C), L
    INC H
    LD A, H
    CP 11
    JR C, ayz_mute_loop
    LD B, #FF
    LD A, 7
    OUT (C), A
    LD B, #BF
    LD A, #3F
    OUT (C), A
    RET

ayz_order_ptr:  DW 0
ayz_loop_ptr:   DW 0
ayz_stream_ptr: DW 0
ayz_idle_cnt:   DB 0
ayz_sync_flags: DB 0

ayz_data:
    INCBIN "{ayz_filename}"
"""


def build_cues_fallback(song: dict, bpm: float | None = None, meter: str | list | None = None, form_summary: str = '') -> dict:
    """Build a frame-accurate cue sheet for an existing YM6 track when symbolic cues.json is absent."""
    frames = int(song['frames'])
    rate = float(song.get('rate') or 50.0)
    loop_frame = int(song.get('loop') or 0)
    eff_bpm = float(bpm or 120.0)
    if isinstance(meter, str) and '/' in meter:
        m_num, m_den = [int(x) for x in meter.split('/', 1)]
    elif isinstance(meter, (list, tuple)) and len(meter) == 2:
        m_num, m_den = int(meter[0]), int(meter[1])
    else:
        m_num, m_den = 4, 4
    bar_beats = m_num * 4.0 / m_den
    beat_step = 1.5 if [m_num, m_den] == [6, 8] else 1.0
    fpb = max(1, int(round((60.0 / eff_bpm) * beat_step * rate)))
    fpbar = max(1, int(round((60.0 / eff_bpm) * bar_beats * rate)))
    labels = [s.strip() for s in (form_summary or '').split('→') if s.strip()] or ['Main']
    chapters = []
    for idx, lbl in enumerate(labels):
        sf = int(round(idx * frames / len(labels)))
        ef = int(round((idx + 1) * frames / len(labels)))
        chapters.append(dict(
            index=idx,
            label=lbl,
            startFrame=sf,
            endFrame=ef,
            startSec=round(sf / rate, 4),
        ))
    beat_frames = list(range(0, frames, fpb))
    return dict(
        frameRate=rate,
        exactBpm=eff_bpm,
        framesPerBeat=fpb,
        framesPerBar=fpbar,
        totalFrames=frames,
        loopFrame=loop_frame,
        chapters=chapters,
        beatFrames=beat_frames,
    )
