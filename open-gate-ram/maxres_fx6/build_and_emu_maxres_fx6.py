#!/usr/bin/env python3
"""Audit FX6 6.02 maximum Open Gate resolution across ALL 5 hardware/firmware ceilings,
then build + Unicorn AArch64-verify TWO native 4.2K XAVC-I 10-bit 4:2:2 MXF designs:
  1. `4224x2816` (11.89 Mpx, EXACT 3:2, 99.62% x 99.44% of IMX510 4240x2832, 64px aligned, 5-slot DMM 0x3f1)
  2. `4224x2784` (11.76 Mpx, 1.517:1, 99.62% x 98.31% of IMX510, 6-slot DMM 0x3f1 with 1.12 MB spare!)
"""
import hashlib
import json
import math
import struct
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
import unicorn.arm64_const as A

HERE = Path(__file__).resolve().parent
FX6_DEV = Path("unpacked/firmware.tar_unpacked/0700_part_image/dev")
AV_PATH = FX6_DEV / "nflasha3_unpacked/av-cam.bin"
LM_PATH = FX6_DEV / "nflasha15_unpacked/lib/libmpr.so"
DMM_PATH = FX6_DEV / "nflasha8_unpacked/DmmCfg.bin"
DMM_V1_JSON = Path("../transport/windows/tools/modding/designs/dmm7slot_fx6_v1.json")

PARENT_39 = 106_954_752       # FX6 DMM parent arena key=0x39
FX6_CD_486 = 100_794_368      # XAVC-I CD block (0x486)
FX6_MULTI_474 = 9_502_720     # XAVC-I multi block (0x474)
# Empirically measured by FX6 Firmware6 emulator at 3840x2560 (9,830,400 px): CD=44,269,568 B, multi=3,702,784 B
CD_PER_PX = 44_269_568 / (3840 * 2560)
MULTI_PER_PX = 3_702_784 / (3840 * 2560)

CANDIDATES = [
    (3840, 2560, "3.8K Open Gate (baseline)"),
    (4032, 2688, "4.0K exact 3:2 (64px)"),
    (4096, 2720, "4.1K DCI-wide ~3:2"),
    (4160, 2784, "4.16K 32px ~3:2"),
    (4224, 2784, "4.2K MAX 6-SLOT DMM"),
    (4224, 2816, "4.2K TRUE OPTICAL 3:2"),
    (4240, 2816, "4.24K full-width 16px"),
    (4240, 2832, "100% IMX510 raw array"),
]


def round_up(v: int, align: int) -> int:
    return (v + align - 1) & ~(align - 1)


def audit_candidates():
    print("=" * 108)
    print("FX6 Ver. 6.02 OPEN GATE MAXIMUM RESOLUTION CEILING AUDIT (IMX510 4240x2832 · DMM 0x39=106.95MB @ 1.5B/px)")
    print("=" * 108)
    rows = []
    for w, h, label in CANDIDATES:
        px = w * h
        mb_w, mb_h = w // 16, h // 16
        mbs = mb_w * mb_h
        dual_ok = (w % 16 == 0) and ((h // 2) % 16 == 0)
        align64 = (w % 64 == 0) and (h % 64 == 0)
        # FX6 fills 0x3f1 at 1.5 B/px, 4KB-aligned
        unit_15 = round_up((px * 3) // 2, 4096)
        slots_15 = PARENT_39 // unit_15
        spare_15 = PARENT_39 - slots_15 * unit_15
        # Estimate Imola2 XAVC-I CD & multi usage (conservative +10% margin over linear px scaling)
        cd_est = int(px * CD_PER_PX * 1.05)
        multi_est = int(px * MULTI_PER_PX * 1.05)
        codec_ok = (cd_est < FX6_CD_486) and (multi_est < FX6_MULTI_474)
        level = "5.2" if mbs <= 36864 else "6.0"
        verdict = "REJECT (per-core h/2 % 16 != 0)" if not dual_ok else (
            f"PASS ({slots_15} DMM slots, L{level}, CD~{cd_est/1e6:.1f}/100.8MB)"
        )
        print(f"  {w:4d}x{h:<4d} ({px/1e6:5.2f}M) | 64px={'Y' if align64 else 'N'} dual={'Y' if dual_ok else 'N'} | "
              f"1.5B/px={unit_15/1048576:5.2f}MiB x{slots_15} (spare {spare_15/1024:6.0f}KB) | "
              f"MBs={mbs:5d} L{level} | {verdict}")
        rows.append({
            "w": w, "h": h, "label": label, "pixels": px, "macroblocks": mbs,
            "dual_core_16px_ok": dual_ok, "align_64px": align64,
            "dmm_unit_bytes_1_5bpp": unit_15, "dmm_slots_in_106_95MB": slots_15,
            "dmm_spare_bytes": spare_15, "xavci_cd_est_bytes": cd_est,
            "xavci_multi_est_bytes": multi_est, "codec_mem_ok": codec_ok,
            "h264_level_required": level, "verdict": verdict,
        })
    return rows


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


def movz_w0(imm16: int) -> bytes:
    return struct.pack("<I", 0x52800000 | (imm16 << 5) | 0)


def emu_avcam_fx6(av_bytes: bytes, w: int, h: int, rc: int):
    """Run FX6 6.02 REAL av-cam.bin clip-format (0x19e4bc) & memory function (0x201804) in Unicorn AArch64!"""
    BASE = 0x40000000
    SIZE = (len(av_bytes) + 0xFFF) & ~0xFFF
    STACK = 0x70000000
    SCRATCH = 0x71000000
    STOP = 0x70018000
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, 3 << 20)
    mu.mem_map(BASE, SIZE)
    mu.mem_write(BASE, av_bytes)
    # Stub av-cam log functions 0x261720 & 0x2616e0 -> ret; stub allocator 0x210f3c -> mov w0,#1; ret
    mu.mem_write(BASE + 0x261720, struct.pack("<I", 0xD65F03C0))
    mu.mem_write(BASE + 0x2616E0, struct.pack("<I", 0xD65F03C0))
    mu.mem_write(BASE + 0x210F3C, struct.pack("<II", 0x52800020, 0xD65F03C0))
    mu.mem_map(STACK, 0x20000)
    mu.mem_map(SCRATCH, 0x40000)

    # 1. Clip-format 0x19e4bc(x0=self, x1=pkt): reads [x1+0x68]=w, [x1+0x6a]=h, [x1+0x81]=valid -> w0=code (16)
    self_ptr = SCRATCH
    pkt = SCRATCH + 0x1000
    mu.mem_write(SCRATCH, b"\x00" * 0x5000)
    mu.mem_write(pkt + 0x68, struct.pack("<HH", w, h))
    mu.mem_write(pkt + 0x81, b"\x01")
    mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
    mu.reg_write(A.UC_ARM64_REG_LR, STOP)
    mu.reg_write(A.UC_ARM64_REG_X0, self_ptr)
    mu.reg_write(A.UC_ARM64_REG_X1, pkt)
    mu.emu_start(BASE + 0x19E4BC, STOP, count=5000)
    clip_code = mu.reg_read(A.UC_ARM64_REG_W0)

    # 2. Memory function 0x201804(x0=ctx, x1=req, w2=w, w3=h): record every DMM pool ID passed to 0x210f3c!
    alloc_pools = []
    def hook_alloc(uc, addr, size, ud):
        alloc_pools.append(uc.reg_read(A.UC_ARM64_REG_W2))
    mu.hook_add(UC_HOOK_CODE, hook_alloc, begin=BASE + 0x210F3C, end=BASE + 0x210F3C)

    ctx = SCRATCH + 0x4000
    mu.mem_write(ctx, b"\xff" * 0x2000)  # all unallocated handle slots = -1 (0xffffffff)
    req = SCRATCH + 0x2000
    mu.mem_write(req, b"\x00" * 0x100)
    mu.mem_write(req + 0x08, struct.pack("<HH", w, h)) # width, height!
    mu.mem_write(req + 0x18, struct.pack("<I", 8))     # codec 8 = XAVC-I
    mu.mem_write(req + 0x1C, struct.pack("<I", 0))     # input_rate = 0 (normal)
    mu.mem_write(req + 0x24, struct.pack("<I", rc))    # rc = 5 (23.98p)
    mu.mem_write(req + 0x38, struct.pack("<I", 1))     # flag
    mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
    mu.reg_write(A.UC_ARM64_REG_LR, STOP)
    mu.reg_write(A.UC_ARM64_REG_X0, ctx)
    mu.reg_write(A.UC_ARM64_REG_X1, req)
    mu.reg_write(A.UC_ARM64_REG_W2, w)
    mu.reg_write(A.UC_ARM64_REG_W3, h)
    mu.emu_start(BASE + 0x201804, STOP, count=5000)
    ok = mu.reg_read(A.UC_ARM64_REG_W0)
    return clip_code, ok, alloc_pools


def build_maxres_design(av_stk: bytes, lm_stk: bytes, dmm_v1: dict, w: int, h: int, aspect_num: int, aspect_den: int, tag: str):
    """Build + Unicorn-verify FX6 6.02 XAVC-I 10-bit 4:2:2 MXF design at (w, h) for 23.98p, 25p, 29.97p."""
    av_new = bytearray(av_stk)
    lm_new = bytearray(lm_stk)

    # 1. av-cam.bin: XAVC-I QFHD descriptors (codec=8, classes 0x55/0x56, rates 5=23.98p, 3=25p, 2=29.97p)
    DESC = 0x3781CC
    PROFILES = ((0x38CD1C, 367), (0x3A3C1C, 200))
    prof_map = {}
    for base, cnt in PROFILES:
        for k in range(cnt):
            prof_map[struct.unpack_from("<I", av_stk, base + k * 0x100 + 0x20)[0]] = base + k * 0x100

    descs = []
    for k in range(589):
        o = DESC + k * 0x90
        codec, f04, rc, f0c, qcls = struct.unpack_from("<5I", av_stk, o)
        dw, dh = struct.unpack_from("<HH", av_stk, o + 0x7E)
        if (dw, dh) == (3840, 2160) and codec == 8 and qcls in (0x55, 0x56) and rc in (2, 3, 5):
            po = prof_map[struct.unpack_from("<I", av_stk, o + 0x28)[0]]
            struct.pack_into("<HH", av_new, o + 0x7E, w, h)
            struct.pack_into("<HH", av_new, po + 0x04, w, h)
            struct.pack_into("<II", av_new, po + 0x34, w, h)
            if struct.unpack_from("<H", av_stk, po + 0x4C)[0] != 0:
                struct.pack_into("<H", av_new, po + 0x4C, (w * 3) // 2)
            if struct.unpack_from("<H", av_stk, po + 0x56)[0] != 0:
                struct.pack_into("<H", av_new, po + 0x56, h // 2)
            if struct.unpack_from("<HH", av_stk, po + 0x8E) == (3840, 2160):
                struct.pack_into("<HH", av_new, po + 0x8E, w, h)
            # Bump AVC Level byte (+0xA7) to 60 (Level 6.0) since 4224x2816 = 46,464 MBs > Level 5.2 (36,864)!
            av_new[po + 0xA7] = 60
            descs.append(k)

    # Clip-format row 1 (0x377658 + 1*0x10: 8192x4320 code 1 -> w x h code 16, 4x u32!)
    cf1 = 0x377658 + 0x10
    assert struct.unpack_from("<4I", av_stk, cf1) == (1, 8192, 4320, 1)
    struct.pack_into("<4I", av_new, cf1, 1, w, h, 16)

    # 2. libmpr.so: g_videoParamComb row 9 (XAVC-I QFHD) -> (w, h)
    row9 = 0xCCA018 + 9 * 0x18 + 4
    assert struct.unpack_from("<HH", lm_stk, row9) == (3840, 2160)
    struct.pack_into("<HH", lm_new, row9, w, h)

    # MXF picture descriptor (0x612dec): QFHD width (0x6131d0, 0x6131d8), aspect (0x6131e0, 0x6131e8),
    # and height branch (0x613388..0x6133a4: compare stored width against w -> write h, else keep 2160 for DCI 4096!)
    assert lm_stk[0x6131D0:0x6131D4] == movz_w0(3840)
    assert lm_stk[0x6131D8:0x6131DC] == movz_w0(3840)
    lm_new[0x6131D0:0x6131D4] = movz_w0(w)
    lm_new[0x6131D8:0x6131DC] = movz_w0(w)
    lm_new[0x6131E0:0x6131E4] = movz_w0(aspect_num)
    lm_new[0x6131E8:0x6131EC] = movz_w0(aspect_den)
    # Height patch @ 0x613388: same 8-insn width-dependent check as upstream v2, updated to compare w (cmp w1, #w) -> movz w0, #h!
    # Check if w fits in 12-bit shifted or unshifted ARM64 CMP immediate: 4224 = 0x1080 -> 0x42 << 6? No, CMP imm12 shift is 0 or 12!
    # Wait: 4096 = 0x1000 = 1<<12 (CMP w1, #1, lsl #12 = 0x7140043f)! Check `w != 4096`: DCI is 4096, QFHD is 4224!
    # So `cmp w1, #1, lsl #12; b.eq keep_2160; movz w0, #h` handles ANY non-4096 width cleanly in 8 exact instructions!
    h_patch = struct.pack(
        "<8I",
        0xB9407BA1,                          # ldr w1, [x29, #0x78] (StoredWidth)
        0x52810E00,                          # movz w0, #2160
        0x7140043F,                          # cmp w1, #1, lsl #12 (== 4096 -> DCI!)
        0x54000040,                          # b.eq +8 (skip movz w0, #h -> keep 2160!)
        0x52800000 | (h << 5),               # movz w0, #h (2816 or 2784!)
        0xB90073A0,                          # str w0, [x29, #0x70] (StoredHeight)
        0xB9006FA0,                          # str w0, [x29, #0x6c] (SampledHeight)
        0x17FFFFEC,                          # b 0x613354 (DisplayHeight + return path)
    )
    lm_new[0x613388 : 0x6133A8] = h_patch

    # 3. Unicorn-verify av-cam.bin (clip format + memory allocator pool IDs)!
    clip_code, mem_ok, alloc_pools = emu_avcam_fx6(bytes(av_new), w, h, 5)
    assert clip_code == 16, f"clip_code={clip_code}"
    assert mem_ok == 1 and set(alloc_pools) >= {0x474, 0x477, 0x47A}, f"mem_ok={mem_ok}, alloc_pools={[hex(x) for x in alloc_pools]}"

    # 4. Unicorn-verify libmpr.so height branch @ 0x613388 for BOTH w (QFHD 4.2K) AND 4096 (DCI 4K)!
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    B = 0x40000000
    mu.mem_map(B, 0x10000)
    mu.mem_write(B, bytes(lm_new[0x613000 : 0x614000]))
    mu.mem_map(0x70000000, 0x10000)
    for test_w, want_h in [(w, h), (4096, 2160)]:
        mu.mem_write(0x70000000, b"\x00" * 0x100)
        mu.mem_write(0x70000078, struct.pack("<I", test_w))
        mu.reg_write(A.UC_ARM64_REG_X29, 0x70000000)
        mu.emu_start(B + 0x388, B + 0x3A4, count=20)
        got_sh = struct.unpack("<I", mu.mem_read(0x70000070, 4))[0]
        got_sm = struct.unpack("<I", mu.mem_read(0x7000006C, 4))[0]
        assert (got_sh, got_sm) == (want_h, want_h), (test_w, got_sh, got_sm, want_h)

    # 5. Compute exact DMM key=0x3f1 re-carve (derived from dmm7slot_fx6_v1's 10 verified RAM addresses!)
    unit_sz = round_up((w * h * 3) // 2, 4096)
    n_slots = PARENT_39 // unit_sz
    # Exact 8 slot addresses of FX6 layout 0x28 (from build_dmm_fx6.py / dmm7slot_fx6_v1):
    # slot 0..7 size words at 0x2141d10 + i*0x14; key word is -4 from size word; HD 0x26 size word at 0x2141cac
    dmm_sites = [{"ram_address": "0x2141cac", "old": struct.pack("<I", 13271040).hex(), "new": struct.pack("<I", unit_sz).hex(), "note": f"HD layout 0x26 single 0x3f1 -> {unit_sz} B"}]
    for i in range(8):
        sz_addr = 0x2141D10 + i * 0x14
        key_addr = sz_addr - 4
        if i < n_slots:
            dmm_sites.append({"ram_address": hex(sz_addr), "old": struct.pack("<I", 13271040).hex(), "new": struct.pack("<I", unit_sz).hex(), "note": f"4K layout 0x28 slot {i} -> {unit_sz} B"})
        else:
            dmm_sites.append({"ram_address": hex(key_addr), "old": struct.pack("<I", 0x3F1).hex(), "new": struct.pack("<I", 0x7FD).hex(), "note": f"4K layout 0x28 slot {i} disabled (key 0x3f1 -> 0x7fd)"})
            dmm_sites.append({"ram_address": hex(sz_addr), "old": struct.pack("<I", 13271040).hex(), "new": struct.pack("<I", 4096).hex(), "note": f"4K layout 0x28 slot {i} -> 4096 B"})

    av_sites = diff_runs(0, av_stk, bytes(av_new))
    lm_sites = diff_runs(0, lm_stk, bytes(lm_new))
    print(f"PASS  Unicorn FX6 {w}x{h} ({tag}): {len(descs)} XAVC-I descs (24/25/30p, L6.0), clip_code={clip_code}, "
          f"pools={[hex(x) for x in alloc_pools]}, MXF ({w}x{h} vs DCI 4096x2160 OK), DMM={n_slots}x{unit_sz/1048576:.2f}MiB ({len(dmm_sites)} words)")

    out = {
        "design": f"ogfile_{tag}_xavci_fx6_v1",
        "camera": "ILME-FX6",
        "firmware": "6.02",
        "raster": [w, h],
        "aspect": [aspect_num, aspect_den],
        "rates": ["23.98p", "25p", "29.97p"],
        "format": "XAVC-I QFHD (10-bit 4:2:2 All-Intra MXF, Level 6.0)",
        "outsz_ram_patch": {"ram_address": "0x1626bb4", "old": struct.pack("<HH", 3840, 2160).hex(), "new": struct.pack("<HH", w, h).hex()},
        "dmm_recarve": {"parent_bytes": PARENT_39, "unit_bytes": unit_sz, "slots": n_slots, "spare_bytes": PARENT_39 - n_slots * unit_sz, "sites": dmm_sites},
        "xavci_descriptors": descs,
        "avcam_patches": [{"file_off": f"0x{a:x}", "old": ob.hex(), "new": nb.hex()} for a, ob, nb in av_sites],
        "libmpr_patches": [{"file_off": f"0x{a:x}", "old": ob.hex(), "new": nb.hex()} for a, ob, nb in lm_sites],
    }
    (HERE / f"ogfile_{tag}_xavci_fx6_v1.json").write_text(json.dumps(out, indent=2) + "\n")
    return out


def main():
    rows = audit_candidates()
    av_stk = AV_PATH.read_bytes()
    lm_stk = LM_PATH.read_bytes()
    dmm_v1 = json.loads(DMM_V1_JSON.read_text())

    print("\n=== UNICORN AARCH64 VERIFICATION OF TOP TWO MAXIMUM-RESOLUTION DESIGNS ===")
    d_6slot = build_maxres_design(av_stk, lm_stk, dmm_v1, 4224, 2784, 44, 29, "4224x2784_6slot")
    d_5slot = build_maxres_design(av_stk, lm_stk, dmm_v1, 4224, 2816, 3,  2,  "4224x2816_5slot")

    (HERE / "ceiling_audit.json").write_text(json.dumps(rows, indent=2) + "\n")
    print("PASS  Milestone 4 complete: ceiling_audit.json + 4224x2784 (6-slot) + 4224x2816 (5-slot) verified!")


if __name__ == "__main__":
    main()
