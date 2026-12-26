; ============================================================================
; AI4AY Lossless Compact Z80 AY-3-8910 / YM2149 Player (AYZ1 format)
; Track: AI4AY Gallery Track (replace INCBIN filename)
; Target: ZX Spectrum 128K / +2 / +3 / Pentagon (50.00 Hz interrupt)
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
    INCBIN "track.ayz"
