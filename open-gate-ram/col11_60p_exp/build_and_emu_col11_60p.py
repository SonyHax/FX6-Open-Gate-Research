#!/usr/bin/env python3
"""Track 2 (EXPERIMENTAL — TEST ON PERSONAL FX3 FIRST, RAM-ONLY!):
IMX510 col 11 (MODE_SEL = 0x21, 10-bit 2-row-per-line fast readout, ~10.5 ms rolling shutter)
4-Byte Hardware Crop Unlock for TRUE 3.8K (3840x2560) 60p / 50p / S&Q 60->24p Open Gate!

Discovery in Sony's 496-register 12-column IMX510 SPI table (FX6 0x010EA3A8 / FX3 0x00F09F84):
  Every 3:2 full-height mode (col 0,1,2,9,10) has: REG 0x0025=0x00, REG 0x0048=0x00, REG 0x0008=0x16, REG 0x000a=0x00.
  Every 16:9 cropped mode (col 3,4,5,8,11) has:   REG 0x0025=0x40 (crop enable), REG 0x0048=0x01/02/05 (crop preset).
  In col 11 (MODE_SEL=0x21, 4240x2392 60p):
    - REG 0x0008: 0x14 -> 0x16
    - REG 0x000a: 0x0e -> 0x00
    - REG 0x0025: 0x40 -> 0x00  (disable 16:9 vertical crop!)
    - REG 0x0048: 0x01 -> 0x00  (crop preset 0 = full 3:2!)
  All other 492 registers (including MODE_SEL=0x21, dual-row SLVS-EC timing, 10-bit link format) stay 100% stock!

Verification in Unicorn (BOTH FX3 7.02 and FX6 6.02):
  1. Emulate REAL Sony SPI shadow-RAM loader (FX3 0x858ede / FX6 0x85e3ba) for mode 10 (0x0820) & 12 (0x08c0),
     proving ONLY the 4 crop registers change in shadow RAM while MODE_SEL=0x21 and all 492 others stay identical!
  2. Emulate REAL Sony Thumb drvparam builder (FX3 0x859d64 / FX6 0x85f296) with col 11 kept intact + win_h 2392->2832
     and y_crop 220->0, keeping col 11's native 38 OB lines and 59.94/50p HMAX=266 timing!
  3. Keep PAIR {L, R}'s 6 LINK_WORDS at stock v10 (10-bit 2-row-per-line!) while applying +440-line active height!
  4. Emulate REAL FX6 AArch64 av-cam.bin (0x19e4bc + 0x201804) at 59.94p, 50p, AND S&Q 60->23.98p (Level 6.0)!
"""
import hashlib
import json
import struct
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import arm_const as A32
import unicorn.arm64_const as A64

HERE = Path(__file__).resolve().parent
FX3_DEV = Path("../fx3_unpacked/firmware.tar_unpacked/0700_part_image/dev")
FX6_DEV = Path("unpacked/firmware.tar_unpacked/0700_part_image/dev")
OGSQ_FX6_V2 = Path("./rates_sq60_fx6/ogsq_fx6_v2.json")
OGSQ_FX3_V2 = Path("../fx3-firmware-research/upstream_designs/ogsq_fx3_v2.json")

CP_BASE = 0x108000
LINK_OFFS = {0x274, 0x27C, 0x280, 0x284, 0x294, 0x2A8}
# OB-line header offsets inside PAIR {L, R} (those belong to OB=122 vs OB=38; for OB=38 col 11, shift only by +440, not +544!)
OB_ONLY_OFFS = {0x008, 0x010, 0x08C, 0x094, 0x290, 0x2B4, 0x310, 0x314, 0x318, 0x320, 0x38C, 0x390,
                0x408, 0x410, 0x418, 0x420, 0x444, 0x498, 0x4A8, 0x4B8}
MOVZ_W0 = lambda imm16: struct.pack("<I", 0x52800000 | (imm16 << 5) | 0)


def diff_runs(base_addr: int, old_b: bytes, new_b: bytes, max_len=32):
    out, i, n = [], 0, len(old_b)
    while i < n:
        if old_b[i] == new_b[i]:
            i += 1
            continue
        s = i
        while i < n and old_b[i] != new_b[i]:
            i += 1
        p = s
        while p < i:
            e = min(p + max_len, i)
            out.append((base_addr + p, old_b[p:e], new_b[p:e]))
            p = e
    return out


def emu_spi_loader(cp_bytes: bytes, loader_va: int, table_va: int, mode_idx: int):
    """Execute Sony's REAL Thumb SPI shadow-RAM loader (FX3 0x858ede / FX6 0x85e3ba) in Unicorn!"""
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x100000, 0x2000000)
    uc.mem_write(CP_BASE, cp_bytes)
    STOP = 0x1F00000
    SP = 0x1E00000
    uc.reg_write(A32.UC_ARM_REG_SP, SP)
    uc.reg_write(A32.UC_ARM_REG_LR, STOP | 1)
    uc.reg_write(A32.UC_ARM_REG_R0, 0)
    uc.reg_write(A32.UC_ARM_REG_R1, mode_idx)
    uc.emu_start(loader_va | 1, STOP, count=200000)

    # Read back every register written into shadow RAM from the 496-row table
    out = {}
    o = table_va
    while True:
        ptr = struct.unpack_from("<I", cp_bytes, o - CP_BASE)[0]
        if ptr == 0:
            break
        reg = struct.unpack_from("<H", cp_bytes, ptr - 2 - CP_BASE)[0]
        val = uc.mem_read(ptr, 1)[0]
        out[reg] = val
        o += 16
    return out


def emu_drvparam(cp_bytes: bytes, cfg: dict, pal: bool) -> bytes:
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x100000, 0x3000000)
    uc.mem_write(CP_BASE, cp_bytes)
    uc.reg_write(A32.UC_ARM_REG_C1_C0_2, uc.reg_read(A32.UC_ARM_REG_C1_C0_2) | (0xF << 20))
    uc.reg_write(A32.UC_ARM_REG_FPEXC, 0x40000000)
    sp = 0x2500000
    T = cfg["T"]
    t60, t50 = (T["tim_b"], T["tim"]) if pal else (T["tim"], T["tim_b"])
    stk_args = [T["crop"], T["win"] - 4, T["cls"], T["rx"], t60, t50,
                T["win"], T["st1"], T["rx2"], T["d"], T["lc"], T["extra"], T["rl"]]
    uc.mem_write(sp, struct.pack(f"<{len(stk_args)}I", *stk_args))
    uc.reg_write(A32.UC_ARM_REG_SP, sp)
    uc.reg_write(A32.UC_ARM_REG_LR, 0x2610001)
    uc.reg_write(A32.UC_ARM_REG_R0, 0x2640000)
    uc.reg_write(A32.UC_ARM_REG_R1, 0x28)
    uc.reg_write(A32.UC_ARM_REG_R2, T["ids"])
    uc.reg_write(A32.UC_ARM_REG_R3, cfg["stored_base"])
    uc.emu_start(cfg["ctor"] | 1, 0x2610000, count=50000)
    uc.reg_write(A32.UC_ARM_REG_SP, sp)
    uc.reg_write(A32.UC_ARM_REG_LR, 0x2610001)
    uc.reg_write(A32.UC_ARM_REG_R0, 0x2640000)
    uc.reg_write(A32.UC_ARM_REG_R1, 0)
    uc.emu_start(cfg["build"] | 1, 0x2610000, count=5000000)
    return bytes(uc.mem_read(cfg["stored_base"], 40 * 0x15C))


def patch_cpapp_col11(cp_stk: bytes, cfg: dict):
    """Build col 11 4-byte crop unlock + full-height 2832 window & 10-bit-LINK_WORDS picture records."""
    cp_new = bytearray(cp_stk)
    T = cfg["T"]

    # 1. Patch the 4 IMX510 col 11 crop registers in the 496-row SPI table!
    #    REG 0x0008 (0x14->0x16), REG 0x000a (0x0e->0x00), REG 0x0025 (0x40->0x00), REG 0x0048 (0x01->0x00)
    want_regs = {0x0008: (0x14, 0x16), 0x000A: (0x0E, 0x00), 0x0025: (0x40, 0x00), 0x0048: (0x01, 0x00)}
    patched_regs = {}
    o = cfg["spi_table"]
    while True:
        ptr = struct.unpack_from("<I", cp_stk, o - CP_BASE)[0]
        if ptr == 0:
            break
        reg = struct.unpack_from("<H", cp_stk, ptr - 2 - CP_BASE)[0]
        if reg in want_regs:
            exp_old, new_v = want_regs[reg]
            va = o + 4 + 11  # column 11!
            assert cp_stk[va - CP_BASE] == exp_old, f"reg {reg:#x} col11 got {cp_stk[va-CP_BASE]:#x}"
            cp_new[va - CP_BASE] = new_v
            patched_regs[reg] = (va, exp_old, new_v)
        o += 16
    assert len(patched_regs) == 4, patched_regs

    # 2. Expand crop (y_start 220 -> 0), win (h 2392 -> 2832, keeping col 11's OB=38!), and lc (y 220->0, 235->15)
    #    for mode 10 (0x0820) and mode 12 (0x08c0) — keeping colmap=11, rx=[5,3,0x870], tim=HMAX 266 untouched!
    for idx in (10, 12):
        # crop table (stride 20): offset +6 = y_start (220 -> 0)
        ca = T["crop"] + idx * 20
        assert struct.unpack_from("<H", cp_stk, ca - CP_BASE + 6)[0] == 220
        struct.pack_into("<H", cp_new, ca - CP_BASE + 6, 0)
        # win table (stride 38): u16[13] = active height (2392 -> 2832); keep win[9]=38 OB lines!
        wa = T["win"] + idx * 38
        assert struct.unpack_from("<H", cp_stk, wa - CP_BASE + 26)[0] == 2392
        struct.pack_into("<H", cp_new, wa - CP_BASE + 26, 2832)
        # lc table (stride 14): u16[4]=220 -> 0, u16[6]=235 -> 15 (keeps lc[6]-lc[4] = 15!)
        la = T["lc"] + idx * 14
        assert struct.unpack_from("<H", cp_stk, la - CP_BASE + 8)[0] == 220
        assert struct.unpack_from("<H", cp_stk, la - CP_BASE + 12)[0] == 235
        struct.pack_into("<H", cp_new, la - CP_BASE + 8, 0)
        struct.pack_into("<H", cp_new, la - CP_BASE + 12, 15)

    # 3. Picture records PAIR {L, R}: start from proven ogsq_v2 geometry delta,
    #    KEEPING all 6 LINK_WORDS at stock v10 (10-bit 2-row-per-line!) AND adjusting OB=38 total-line fields (+440 vs +544)!
    ref = json.loads(cfg["ogsq_ref"].read_text())
    ref_sites = ref["cpapp_patches"] if "cpapp_patches" in ref else ref["patches"]
    for base in (cfg["pair_L"], cfg["pair_R"]):
        # Apply reference geometry words, skipping LINK_WORDS!
        for s in ref_sites:
            a = int(s["addr"], 16) if "addr" in s else int(s["address"], 16)
            if base <= a < base + 0xBB8:
                nb = bytes.fromhex(s["new"])
                cp_new[a - CP_BASE : a - CP_BASE + len(nb)] = nb
        # Restore the 6 LINK_WORDS to stock v10 (10-bit 2-row-per-line)!
        for loff in LINK_OFFS:
            cp_new[base - CP_BASE + loff : base - CP_BASE + loff + 4] = cp_stk[base - CP_BASE + loff : base - CP_BASE + loff + 4]
        # Restore OB-header-only offsets to stock OB=38, and adjust OB+active totals (2516->2956 instead of 3060, delta -104)!
        for ooff in OB_ONLY_OFFS:
            cp_new[base - CP_BASE + ooff : base - CP_BASE + ooff + 4] = cp_stk[base - CP_BASE + ooff : base - CP_BASE + ooff + 4]
        for off in (0x004, 0x088, 0x238, 0x2A0, 0x300, 0x30C, 0x31C, 0x32C, 0x384, 0x394, 0x39C, 0x3A0,
                    0x3FC, 0x404, 0x40C, 0x414, 0x41C, 0x424, 0x42C, 0x430, 0x434, 0x438, 0x43C, 0x440,
                    0x448, 0x44C, 0x450, 0xB1C, 0xB40, 0xB44, 0xB48, 0xB58):
            ov = struct.unpack_from("<I", cp_stk, base - CP_BASE + off)[0]
            nv = struct.unpack_from("<I", cp_new, base - CP_BASE + off)[0]
            # For every halfword that jumped by +456 (2420->2876, OB+16) or +544 (2515->3059, OB+104), rebase to +440!
            lo_o, hi_o = ov & 0xFFFF, ov >> 16
            lo_n, hi_n = nv & 0xFFFF, nv >> 16
            if lo_n - lo_o in (456, 544):
                lo_n = lo_o + 440
            if hi_n - hi_o in (456, 544):
                hi_n = hi_o + 440
            struct.pack_into("<I", cp_new, base - CP_BASE + off, (hi_n << 16) | lo_n)

    # 4. Unicorn-verify REAL SPI shadow-RAM loader (stock vs patched) for BOTH mode 10 (0x0820) & 12 (0x08c0)!
    for idx in (10, 12):
        s_stk = emu_spi_loader(cp_stk, cfg["spi_loader"], cfg["spi_table"], idx)
        s_new = emu_spi_loader(bytes(cp_new), cfg["spi_loader"], cfg["spi_table"], idx)
        changed = {r: (s_stk[r], s_new[r]) for r in s_stk if s_stk[r] != s_new[r]}
        assert changed == want_regs, f"{cfg['name']} mode {idx} SPI diff mismatch: {changed}"
        assert s_new[0x0001] == 0x21, f"MODE_SEL must remain 0x21, got {s_new[0x0001]:#x}"

    # 5. Unicorn-verify REAL Thumb drvparam builder (NTSC + PAL):
    #    - modes 10 & 12: geometry (win/crop/lc) + 2-byte SPI table checksum (+0xb8..+0xb9) updated
    #    - other 8 col-11 modes (11,13,16,17,18,19,20,21): ONLY the 2-byte SPI checksum (+0xb8..+0xb9) changes!
    #    - all 30 non-col-11 modes: 0 bytes changed!
    col11_other = {11, 13, 16, 17, 18, 19, 20, 21}
    stored_diffs = {}
    for pal in (False, True):
        r_stk = emu_drvparam(cp_stk, cfg, pal)
        r_new = emu_drvparam(bytes(cp_new), cfg, pal)
        for i in range(40):
            a, b = r_stk[i * 0x15C : (i + 1) * 0x15C], r_new[i * 0x15C : (i + 1) * 0x15C]
            if i in (10, 12):
                assert a != b, f"mode {i} did not update!"
                stored_diffs[f"{'pal' if pal else 'ntsc'}_{i}"] = [
                    {"off": hex(j), "old": f"{a[j]:02x}", "new": f"{b[j]:02x}"} for j in range(0x15C) if a[j] != b[j]
                ]
            elif i in col11_other:
                diffs = [j for j in range(0x15C) if a[j] != b[j]]
                assert set(diffs) <= {0xB8, 0xB9}, f"col11 sibling mode {i} unexpected diffs: {diffs}"
            else:
                assert a == b, f"non-col11 mode {i} changed!"

    return bytes(cp_new), patched_regs, stored_diffs


def patch_and_emu_fx6_avcam_60p(av_stk: bytes, lm_stk: bytes):
    """Patch FX6 av-cam.bin QFHD 23.98/25/29.97/50/59.94p + S&Q 60/120p -> 3840x2560 @ Level 6.0 & Unicorn-verify!"""
    W, H = 3840, 2560
    av_new = bytearray(av_stk)
    lm_new = bytearray(lm_stk)
    DESC = 0x3781CC
    PROFILES = ((0x38CD1C, 367), (0x3A3C1C, 200))
    prof_map = {}
    for base, cnt in PROFILES:
        for k in range(cnt):
            prof_map[struct.unpack_from("<I", av_stk, base + k * 0x100 + 0x20)[0]] = base + k * 0x100

    n_xi, n_xl = 0, 0
    for k in range(589):
        o = DESC + k * 0x90
        codec, f04, rc, f0c, qcls = struct.unpack_from("<5I", av_stk, o)
        dw, dh = struct.unpack_from("<HH", av_stk, o + 0x7E)
        if (dw, dh) != (3840, 2160) or rc not in (0, 1, 2, 3, 5):  # ALL rates: 59.94, 50, 29.97, 25, 23.98 + S&Q!
            continue
        is_xi = (codec == 8 and qcls in (0x55, 0x56))
        is_xl = (codec == 5 and qcls in (0x15, 0x17, 0x18, 0x1A))
        if not (is_xi or is_xl):
            continue
        po = prof_map[struct.unpack_from("<I", av_stk, o + 0x28)[0]]
        struct.pack_into("<HH", av_new, o + 0x7E, W, H)
        struct.pack_into("<HH", av_new, po + 0x04, W, H)
        struct.pack_into("<II", av_new, po + 0x34, W, H)
        if struct.unpack_from("<H", av_stk, po + 0x4C)[0] != 0:
            struct.pack_into("<H", av_new, po + 0x4C, (W * 3) // 2)
        if struct.unpack_from("<H", av_stk, po + 0x56)[0] != 0:
            struct.pack_into("<H", av_new, po + 0x56, H // 2)
        if struct.unpack_from("<HH", av_stk, po + 0x8E) == (3840, 2160):
            struct.pack_into("<HH", av_new, po + 0x8E, W, H)
        # Level 6.0 (60): 3840x2560 @ 59.94p = 2,301,696 MB/s (> L5.2 2,073,600, well under L6.0 4,177,920!)
        av_new[po + 0xA7] = 60
        if is_xi: n_xi += 1
        else: n_xl += 1

    struct.pack_into("<4I", av_new, 0x377658 + 0x10, 1, W, H, 16)
    for ridx in (7, 8, 9):
        off = 0xCCA018 + ridx * 0x18 + 4
        if struct.unpack_from("<HH", lm_stk, off) == (3840, 2160):
            struct.pack_into("<HH", lm_new, off, W, H)
    lm_new[0x6131E0:0x6131E4] = MOVZ_W0(3)
    lm_new[0x6131E8:0x6131EC] = MOVZ_W0(2)
    lm_new[0x613388:0x6133A8] = struct.pack(
        "<8I", 0xB94077A1, 0x7140043F, 0x54000060, 0x52800000 | (H << 5),
        0x14000002, 0x52810E00, 0xD503201F, 0xD503201F,
    )

    # Unicorn verify 59.94p, 50p, AND S&Q 60->23.98p!
    BASE = 0x40000000
    SIZE = (len(av_new) + 0xFFF) & ~0xFFF
    STACK, SCRATCH, STOP = 0x70000000, 0x71000000, 0x70018000
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A64.UC_ARM64_REG_CPACR_EL1, 3 << 20)
    mu.mem_map(BASE, SIZE)
    mu.mem_write(BASE, bytes(av_new))
    mu.mem_write(BASE + 0x261720, struct.pack("<I", 0xD65F03C0))
    mu.mem_write(BASE + 0x2616E0, struct.pack("<I", 0xD65F03C0))
    mu.mem_write(BASE + 0x210F3C, struct.pack("<II", 0x52800020, 0xD65F03C0))
    mu.mem_map(STACK, 0x20000)
    mu.mem_map(SCRATCH, 0x40000)
    allocs = []
    mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, u: allocs.append(uc.reg_read(A64.UC_ARM64_REG_W2)),
                begin=BASE + 0x210F3C, end=BASE + 0x210F3C)

    for label, cod, ir, rc, exp in [
        ("XAVC-I 59.94p",      8,  0, 0, {0x486, 0x474, 0x477, 0x47A}),
        ("XAVC-I 50p",         8,  0, 1, {0x486, 0x474, 0x477, 0x47A}),
        ("XAVC-I S&Q 60->24p", 8, 60, 5, {0x486, 0x474, 0x477, 0x47A}),
        ("XAVC-L 59.94p",      5,  0, 0, {0x473, 0x476, 0x479}),
        ("XAVC-L S&Q 60->24p", 5, 60, 5, {0x473, 0x476, 0x479}),
    ]:
        allocs.clear()
        ctx, req = SCRATCH + 0x4000, SCRATCH + 0x2000
        mu.mem_write(ctx, b"\xff" * 0x2000)
        mu.mem_write(req, b"\x00" * 0x100)
        mu.mem_write(req + 0x08, struct.pack("<HH", W, H))
        mu.mem_write(req + 0x18, struct.pack("<I", cod))
        mu.mem_write(req + 0x1C, struct.pack("<I", ir))
        mu.mem_write(req + 0x24, struct.pack("<I", rc))
        mu.mem_write(req + 0x38, struct.pack("<I", 1))
        mu.reg_write(A64.UC_ARM64_REG_SP, STACK + 0x10000)
        mu.reg_write(A64.UC_ARM64_REG_LR, STOP)
        mu.reg_write(A64.UC_ARM64_REG_X0, ctx)
        mu.reg_write(A64.UC_ARM64_REG_X1, req)
        mu.reg_write(A64.UC_ARM64_REG_W2, 0)
        mu.reg_write(A64.UC_ARM64_REG_W3, 0)
        mu.emu_start(BASE + 0x201804, STOP, count=5000)
        assert mu.reg_read(A64.UC_ARM64_REG_W0) == 1 and set(allocs) == exp, (label, allocs)

    return bytes(av_new), bytes(lm_new), n_xi, n_xl


def main():
    CFGS = [
        {
            "name": "fx3_702", "camera": "ILME-FX3", "cp_path": FX3_DEV / "nflasha8_unpacked/cpapp-b.bin",
            "spi_loader": 0x858EDE, "spi_table": 0x00F09F84,
            "ctor": 0x859266, "build": 0x859D64, "stored_base": 0x1FDD574,
            "pair_L": 0xBB31D8, "pair_R": 0xBB3D90, "ogsq_ref": OGSQ_FX3_V2,
            "T": {"ids": 0xC53790, "crop": 0xC53830, "cls": 0xC53B50, "rx": 0xC53FB0, "tim": 0xC54190,
                  "tim_b": 0xC54550, "rx2": 0xC54910, "d": 0xC54B90, "extra": 0xC54FF0,
                  "win": 0xD46FAC, "st1": 0xD4759C, "lc": 0xD47B8C, "rl": 0xD47DBC},
        },
        {
            "name": "fx6_602", "camera": "ILME-FX6", "cp_path": FX6_DEV / "nflasha8_unpacked/cpapp-b.bin",
            "spi_loader": 0x85E3BA, "spi_table": 0x010EA3A8,
            "ctor": 0x85E742, "build": 0x85F296, "stored_base": 0x2196504,
            "pair_L": 0xD5F5A0, "pair_R": 0xD60158, "ogsq_ref": OGSQ_FX6_V2,
            "T": {"ids": 0xE009FC, "crop": 0xE00A9C, "cls": 0xE00DBC, "rx": 0xE0121C, "tim": 0xE013FC,
                  "tim_b": 0xE017BC, "rx2": 0xE01B7C, "d": 0xE01DFC, "extra": 0xC54FF0 + (0xE009FC - 0xC53790),
                  "win": 0xE9B202, "st1": 0xE9B7F2, "lc": 0xE9BDE2, "rl": 0xE9C012},
        },
    ]

    for cfg in CFGS:
        cp_stk = cfg["cp_path"].read_bytes()
        cp_new, pregs, stored_diffs = patch_cpapp_col11(cp_stk, cfg)
        cp_sites = diff_runs(CP_BASE, cp_stk, cp_new)
        out = {
            "design": f"col11_60p_38k_{cfg['name']}_exp_v1",
            "status": "EXPERIMENTAL_SILICON_TEST_REQUIRED — TEST RAM-ONLY ON PERSONAL FX3 FIRST! Never run on borrowed FX6 before FX3 validates col 11 crop unlock.",
            "camera": cfg["camera"],
            "build": cfg["name"],
            "imx510_col11_crop_unlock": {
                hex(r): {"va": hex(va), "old": hex(ov), "new": hex(nv)} for r, (va, ov, nv) in sorted(pregs.items())
            },
            "expected_readout_ms": 10.46,
            "supported_rates_if_silicon_accepts": "23.98p, 25p, 29.97p, 50p, 59.94p, AND 3.8K S&Q 1-60fps (60->24p, 50->25p)",
            "unicorn_verified": {
                "spi_loader": f"PASS ({hex(cfg['spi_loader'])}, MODE_SEL=0x21 preserved, ONLY 4 crop regs changed)",
                "drvparam_ntsc_pal": f"PASS ({hex(cfg['build'])}, modes 10 & 12 full-height + 8 col11 siblings checksum-only + 30 non-col11 untouched)",
                "link_words": "100% stock v10 (10-bit 2-row-per-line preserved)",
            },
            "stored_records_base": hex(cfg["stored_base"]),
            "stored_records_diffs": stored_diffs,
            "patches": {
                "cpapp-b.bin": [{"va": hex(a), "old": o.hex(), "new": n.hex()} for a, o, n in cp_sites],
            },
        }
        if cfg["name"] == "fx6_602":
            av_stk = (FX6_DEV / "nflasha3_unpacked/av-cam.bin").read_bytes()
            lm_stk = (FX6_DEV / "nflasha15_unpacked/lib/libmpr.so").read_bytes()
            av_new, lm_new, n_xi, n_xl = patch_and_emu_fx6_avcam_60p(av_stk, lm_stk)
            out["patches"]["av-cam.bin"] = [{"va": hex(a), "old": o.hex(), "new": n.hex()} for a, o, n in diff_runs(0, av_stk, av_new)]
            out["patches"]["libmpr.so"] = [{"va": hex(a), "old": o.hex(), "new": n.hex()} for a, o, n in diff_runs(0, lm_stk, lm_new)]
            out["unicorn_verified"]["avcam_60p_and_sq60"] = f"PASS (5/5 cases @ 3840x2560 L6.0: XAVC-I={n_xi} + XAVC-L={n_xl} descs)"

        p = HERE / f"col11_60p_38k_{cfg['name']}_exp_v1.json"
        p.write_text(json.dumps(out, indent=2))
        extra = f", av-cam 60p+SQ60 PASS (XI={n_xi}, XL={n_xl})" if cfg["name"] == "fx6_602" else ""
        print(f"PASS  {p.name}: SPI loader PASS (4 crop regs, MODE_SEL=0x21), drvparam PASS (modes 10&12), cpapp={len(cp_sites)} sites{extra}")

    print("PASS  Track 2 complete: IMX510 col 11 4-byte crop unlock built & Unicorn-verified for FX3 7.02 & FX6 6.02!")


if __name__ == "__main__":
    main()
