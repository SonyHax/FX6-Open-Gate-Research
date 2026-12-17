#!/usr/bin/env python3
"""Track 1: Build + Unicorn-verify FX6 Ver. 6.02 3.8K & 4.2K Full-Frame Open Gate S&Q (1-36 fps)!
- Sensor side: proven IMX510 col 1 (0xe011, 4240x2832 12-bit, HMAX=313, ~27.2 ms readout -> 36.75 fps silicon ceiling)
  on 0x0820 & 0x08c0 (which FX6 uses for BOTH normal 4K AND 4K S&Q 1-60p!).
- Codec side: patches ALL FX6 av-cam.bin QFHD XAVC-I (codec=8, qcls=0x55/0x56, normal f04=0 + S&Q f04=60/120)
  AND XAVC-L (codec=5, qcls=0x18/0x1a, normal f04=0 + S&Q f04=120) at 23.98p, 25p, 29.97p base rates,
  plus libmpr.so MXF picture descriptors and DmmCfg.bin!
- Unicorn AArch64-verifies BOTH normal (in_rate=0) AND S&Q (in_rate=30, 36) in av-cam.bin 0x19e4bc & 0x201804!
"""
import hashlib
import json
import struct
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
import unicorn.arm64_const as A

HERE = Path(__file__).resolve().parent
FX6_DEV = Path("unpacked/firmware.tar_unpacked/0700_part_image/dev")
AV_PATH = FX6_DEV / "nflasha3_unpacked/av-cam.bin"
LM_PATH = FX6_DEV / "nflasha15_unpacked/lib/libmpr.so"
DMM_V1_JSON = Path("../transport/windows/tools/modding/designs/dmm7slot_fx6_v1.json")

PARENT_39 = 106_954_752
MOVZ_W0 = lambda imm16: struct.pack("<I", 0x52800000 | (imm16 << 5) | 0)


def round_up(v: int, align: int) -> int:
    return (v + align - 1) & ~(align - 1)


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


def emu_avcam_sq(av_bytes: bytes, w: int, h: int, cases):
    """Run REAL FX6 av-cam.bin clip-format (0x19e4bc) & memory allocator (0x201804) in Unicorn AArch64!"""
    BASE = 0x40000000
    SIZE = (len(av_bytes) + 0xFFF) & ~0xFFF
    STACK, SCRATCH, STOP = 0x70000000, 0x71000000, 0x70018000
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, 3 << 20)
    mu.mem_map(BASE, SIZE)
    mu.mem_write(BASE, av_bytes)
    mu.mem_write(BASE + 0x261720, struct.pack("<I", 0xD65F03C0))
    mu.mem_write(BASE + 0x2616E0, struct.pack("<I", 0xD65F03C0))
    mu.mem_write(BASE + 0x210F3C, struct.pack("<II", 0x52800020, 0xD65F03C0))
    mu.mem_map(STACK, 0x20000)
    mu.mem_map(SCRATCH, 0x40000)

    # 1. Clip format check
    pkt = SCRATCH + 0x1000
    mu.mem_write(SCRATCH, b"\x00" * 0x5000)
    mu.mem_write(pkt + 0x68, struct.pack("<HH", w, h))
    mu.mem_write(pkt + 0x81, b"\x01")
    mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
    mu.reg_write(A.UC_ARM64_REG_LR, STOP)
    mu.reg_write(A.UC_ARM64_REG_X0, SCRATCH)
    mu.reg_write(A.UC_ARM64_REG_X1, pkt)
    mu.emu_start(BASE + 0x19E4BC, STOP, count=5000)
    clip_code = mu.reg_read(A.UC_ARM64_REG_W0)

    # 2. Memory allocator check across normal + S&Q rates (w2=0, w3=0 = normal non-override call!)
    allocs = []
    mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, u: allocs.append(uc.reg_read(A.UC_ARM64_REG_W2)),
                begin=BASE + 0x210F3C, end=BASE + 0x210F3C)
    results = []
    for label, codec, in_rate, rc, expected_pools in cases:
        allocs.clear()
        ctx = SCRATCH + 0x4000
        req = SCRATCH + 0x2000
        mu.mem_write(ctx, b"\xff" * 0x2000)
        mu.mem_write(req, b"\x00" * 0x100)
        mu.mem_write(req + 0x08, struct.pack("<HH", w, h))
        mu.mem_write(req + 0x18, struct.pack("<I", codec))
        mu.mem_write(req + 0x1C, struct.pack("<I", in_rate))
        mu.mem_write(req + 0x24, struct.pack("<I", rc))
        mu.mem_write(req + 0x38, struct.pack("<I", 1))
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
        mu.reg_write(A.UC_ARM64_REG_LR, STOP)
        mu.reg_write(A.UC_ARM64_REG_X0, ctx)
        mu.reg_write(A.UC_ARM64_REG_X1, req)
        mu.reg_write(A.UC_ARM64_REG_W2, 0)
        mu.reg_write(A.UC_ARM64_REG_W3, 0)
        mu.emu_start(BASE + 0x201804, STOP, count=5000)
        ok = mu.reg_read(A.UC_ARM64_REG_W0)
        assert ok == 1 and set(allocs) == expected_pools, (
            f"FAIL {label}: ok={ok}, got={[hex(x) for x in allocs]}, exp={[hex(x) for x in expected_pools]}"
        )
        results.append({"case": label, "ok": ok, "pools": [hex(x) for x in allocs]})
    return clip_code, results


def build_sq36_variant(av_stk, lm_stk, dmm_v1, w, h, aspect_num, aspect_den, include_xavcl, tag):
    av_new = bytearray(av_stk)
    lm_new = bytearray(lm_stk)

    DESC = 0x3781CC
    PROFILES = ((0x38CD1C, 367), (0x3A3C1C, 200))
    prof_map = {}
    for base, cnt in PROFILES:
        for k in range(cnt):
            prof_map[struct.unpack_from("<I", av_stk, base + k * 0x100 + 0x20)[0]] = base + k * 0x100

    xavci_descs, xavcl_descs = [], []
    mbs = (w // 16) * (h // 16)
    # Level 5.2 = 36864 MBs / 2,073,600 MB/s; 3840x2560 = 38400 MBs -> ALWAYS Level 6.0 (60)!
    lvl_byte = 60 if mbs > 36864 else 52

    for k in range(589):
        o = DESC + k * 0x90
        codec, f04, rc, f0c, qcls = struct.unpack_from("<5I", av_stk, o)
        dw, dh = struct.unpack_from("<HH", av_stk, o + 0x7E)
        if (dw, dh) != (3840, 2160) or rc not in (2, 3, 5):
            continue
        is_xi = (codec == 8 and qcls in (0x55, 0x56))
        is_xl = (include_xavcl and codec == 5 and qcls in (0x18, 0x1A))
        if not (is_xi or is_xl):
            continue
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
        av_new[po + 0xA7] = lvl_byte
        (xavci_descs if is_xi else xavcl_descs).append((k, f04, rc))

    # Clip-format row 1 (8192x4320 -> w x h code 16)
    cf1 = 0x377658 + 0x10
    struct.pack_into("<4I", av_new, cf1, 1, w, h, 16)

    # libmpr.so g_videoParamComb rows: row 9 = XAVC-I QFHD; rows 7,8 = XAVC-L QFHD
    rows_to_patch = [9] + ([7, 8] if include_xavcl else [])
    for ridx in rows_to_patch:
        off = 0xCCA018 + ridx * 0x18 + 4
        if struct.unpack_from("<HH", lm_stk, off) == (3840, 2160):
            struct.pack_into("<HH", lm_new, off, w, h)

    # MXF picture descriptor (0x612dec)
    lm_new[0x6131D0:0x6131D4] = MOVZ_W0(w)
    lm_new[0x6131D8:0x6131DC] = MOVZ_W0(w)
    lm_new[0x6131E0:0x6131E4] = MOVZ_W0(aspect_num)
    lm_new[0x6131E8:0x6131EC] = MOVZ_W0(aspect_den)
    h_patch = struct.pack(
        "<8I",
        0xB94077A1,  # ldr w1, [x29, #0x74]
        0x7140043F,  # cmp w1, #0x1000 (DCI 4096)
        0x54000060,  # b.eq +12 (keep 2160)
        0x52800000 | (h << 5),
        0x14000002,  # b +8
        0x52810E00,  # mov w0, #2160
        0xD503201F,  # nop
        0xD503201F,  # nop
    )
    lm_new[0x613388:0x6133A8] = h_patch

    # Unicorn verify normal + S&Q 30->24p + S&Q 36->24p!
    xi_pools = {0x486, 0x474, 0x477, 0x47A}
    xl_pools = {0x473, 0x476, 0x479}
    cases = [
        ("XAVC-I normal 23.98p",    8,  0, 5, xi_pools),
        ("XAVC-I S&Q 30->23.98p",   8, 30, 5, xi_pools),
        ("XAVC-I S&Q 36->23.98p",   8, 36, 5, xi_pools),
        ("XAVC-I S&Q 36->25p",      8, 36, 3, xi_pools),
        ("XAVC-I S&Q 36->29.97p",   8, 36, 2, xi_pools),
    ]
    if include_xavcl:
        cases.extend([
            ("XAVC-L normal 23.98p",  5,  0, 5, xl_pools),
            ("XAVC-L S&Q 30->23.98p", 5, 30, 5, xl_pools),
            ("XAVC-L S&Q 36->23.98p", 5, 36, 5, xl_pools),
        ])
    clip_code, emu_res = emu_avcam_sq(bytes(av_new), w, h, cases)
    assert clip_code == 16

    # DMM sizing @ 1.5 B/px (exact FX6 layout 0x26 / 0x28 RAM addresses from dmm7slot_fx6_v1)
    unit_sz = round_up((w * h * 3) // 2, 4096)
    n_slots = PARENT_39 // unit_sz
    dmm_sites = [{"ram_address": "0x2141cac", "old": struct.pack("<I", 13271040).hex(), "new": struct.pack("<I", unit_sz).hex()}]
    for i in range(8):
        sz_addr = 0x2141D10 + i * 0x14
        key_addr = sz_addr - 4
        if i < n_slots:
            dmm_sites.append({"ram_address": hex(sz_addr), "old": struct.pack("<I", 13271040).hex(), "new": struct.pack("<I", unit_sz).hex()})
        else:
            dmm_sites.append({"ram_address": hex(key_addr), "old": struct.pack("<I", 0x3F1).hex(), "new": struct.pack("<I", 0x7FD).hex()})
            dmm_sites.append({"ram_address": hex(sz_addr), "old": struct.pack("<I", 13271040).hex(), "new": struct.pack("<I", 4096).hex()})

    out = {
        "design": f"sq36_{tag}_fx6_v1",
        "build": "fx6_602",
        "camera": "ILME-FX6",
        "resolution": f"{w}x{h}",
        "max_sq_fps_col1": 36,
        "sensor_timing_note": "IMX510 col 1 (0xe011, 4240x2832 12-bit, HMAX=313) has 27.2ms readout -> 36.75 fps ceiling. Pair with ogsq_fx6_v2.json! Set S&Q FPS <= 36 (e.g. 30->24p 1.25x or 36->24p 1.5x); 48/50/60p will fail in col 1.",
        "dmm_0x3f1": {"unit_bytes": unit_sz, "slots": n_slots, "spare_bytes": PARENT_39 - n_slots * unit_sz},
        "descriptors": {"xavci_count": len(xavci_descs), "xavcl_count": len(xavcl_descs)},
        "unicorn_verified": {"clip_code": clip_code, "avcam_cases": emu_res},
        "patches": {
            "av-cam.bin": [{"va": hex(a), "old": o.hex(), "new": n.hex()} for a, o, n in diff_runs(0, av_stk, bytes(av_new))],
            "libmpr.so":  [{"va": hex(a), "old": o.hex(), "new": n.hex()} for a, o, n in diff_runs(0, lm_stk, bytes(lm_new))],
            "DmmCfg.bin": dmm_sites,
        },
    }
    path = HERE / f"sq36_{tag}_fx6_v1.json"
    path.write_text(json.dumps(out, indent=2))
    print(f"PASS  {path.name}: {w}x{h} (XAVC-I={len(xavci_descs)}, XAVC-L={len(xavcl_descs)}, L{lvl_byte/10:.1f}), "
          f"Unicorn {len(emu_res)}/{len(emu_res)} normal+S&Q(30/36fps) PASS, DMM={n_slots}x{unit_sz/1048576:.2f}MiB")


def main():
    av_stk = AV_PATH.read_bytes()
    lm_stk = LM_PATH.read_bytes()
    dmm_v1 = json.loads(DMM_V1_JSON.read_text())
    build_sq36_variant(av_stk, lm_stk, dmm_v1, 3840, 2560, 3, 2, True,  "38k")
    build_sq36_variant(av_stk, lm_stk, dmm_v1, 4224, 2784, 44, 29, False, "42k_2784_6slot")
    build_sq36_variant(av_stk, lm_stk, dmm_v1, 4224, 2816, 3, 2, False, "42k_2816_5slot")
    print("PASS  Track 1 complete: all 3 FX6 4K S&Q (1-36 fps) designs Unicorn-verified!")


if __name__ == "__main__":
    main()
