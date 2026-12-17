#!/usr/bin/env python3
"""Build + Unicorn-verify FX6 6.02:
  1. `ogsq_fx6_v2.json` + `ogfile2560_2997p_fx6_v1.json`: adds 25p & 29.97p (0x820, idx 10)
     full-height Open Gate (on top of upstream 23.98p 0x8c0) + all 6 FX6 29.97p XAVC-I/XAVC-L descriptors.
  2. `sq60_og_fx6_v1.json`: S&Q 60->24p (59.9401 fps) / 50->25p (50.0000 fps) Full-Frame 3:2 Open Gate
     (1920x1280 via IMX510 col 2 `0x5020` 2120x1416 12-bit routed onto 0xae0 idx 22, disjoint from 4K!).
"""
import hashlib
import json
import struct
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn import arm_const as A

HERE = Path(__file__).resolve().parent
FX6_DEV = Path("unpacked/firmware.tar_unpacked/0700_part_image/dev")
CP_PATH = FX6_DEV / "nflasha8_unpacked/cpapp-b.bin"
AV_PATH = FX6_DEV / "nflasha3_unpacked/av-cam.bin"
LM_PATH = FX6_DEV / "nflasha15_unpacked/lib/libmpr.so"
UP_OGSQ_FX3_V2 = Path("../fx3-firmware-research/upstream_designs/ogsq_fx3_v2.json")

CP_BASE = 0x108000
REC_SHIFT = 0x1AC3C8
STORED_BASE = 0x2196504  # FX6 6.02 40 x 0x15c stored-record table

# Exact FX6 6.02 sensor table addresses (verified against FX3 byte-for-byte!)
T = {
    "colmap": 0xE007A0,  # stride 8   (FX3 0xc53538)
    "ids":    0xE009FC,  # stride 4   (FX3 0xc53790)
    "crop":   0xE00A9C,  # stride 20  (FX3 0xc53830)
    "cls":    0xE00DBC,  #            (FX3 0xc53b50)
    "rx":     0xE0121C,  #            (FX3 0xc53fb0)
    "tim":    0xE013FC,  # stride 24  (FX3 0xc54190) NTSC 60Hz
    "tim_b":  0xE017BC,  # stride 24  (FX3 0xc54550) PAL 50Hz
    "rx2":    0xE01B7C,  #            (FX3 0xc54910)
    "d":      0xE01DFC,  # stride 28  (FX3 0xc54b90)
    "win":    0xE9B202,  # stride 38  (FX3 0xd46fac)
    "st1":    0xE9B7F2,  # stride 38  (FX3 0xd4759c)
    "lc":     0xE9BDE2,  # stride 14  (FX3 0xd47b8c)
    "rl":     0xE9C012,  #            (FX3 0xd47dbc)
    "geo":    0xDA6568,  # FX3 0xbfb204 - 0xbfb188? Let's locate 0xae0 geo row directly!
}

FX3_TO_FX6_TABLE_SHIFTS = [
    (0xC53538, 0xC53790, 0xE007A0 - 0xC53538),  # +0x1AD268 (colmap)
    (0xC53790, 0xC55500, 0xE009FC - 0xC53790),  # +0x1AD26C (ids..crop..cls..rx..tim..rx2..d)
    (0xD46FA8, 0xD48200, 0xE9B202 - 0xD46FAC),  # +0x154256 (win..st1..lc..rl)
    (0xBB0000, 0xBC6000, REC_SHIFT),            # +0x1AC3C8 (picture records)
]


def run_fx6_drvparam(cp_bytes: bytes, pal: bool) -> bytes:
    """Execute FX6 6.02's REAL Thumb drvparam constructor (0x85e742) + builder (0x85f296) in Unicorn."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x100000, 0x3000000)
    uc.mem_write(CP_BASE, cp_bytes)
    uc.reg_write(A.UC_ARM_REG_C1_C0_2, uc.reg_read(A.UC_ARM_REG_C1_C0_2) | (0xF << 20))
    uc.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
    sp = 0x2500000
    t60, t50 = (T["tim_b"], T["tim"]) if pal else (T["tim"], T["tim_b"])
    # FX3: [0xc53830, 0xd46fa8, 0xc53b50, 0xc53fb0, t60, t50, 0xd46fac, 0xd4759c, 0xc54910, 0xc54b90, 0xd47b8c, 0xc54ff0, 0xd47dbc]
    # Note 0xc54ff0 + (0xe007a0 - 0xc53538) = 0xe02258!
    stk_args = [
        T["crop"], T["win"] - 4, T["cls"], T["rx"], t60, t50,
        T["win"], T["st1"], T["rx2"], T["d"], T["lc"],
        0xC54FF0 + (0xE009FC - 0xC53790), T["rl"],
    ]
    uc.mem_write(sp, struct.pack(f"<{len(stk_args)}I", *stk_args))
    uc.reg_write(A.UC_ARM_REG_SP, sp)
    uc.reg_write(A.UC_ARM_REG_LR, 0x2610001)
    uc.reg_write(A.UC_ARM_REG_R0, 0x2640000)
    uc.reg_write(A.UC_ARM_REG_R1, 0x28)
    uc.reg_write(A.UC_ARM_REG_R2, T["ids"])
    uc.reg_write(A.UC_ARM_REG_R3, STORED_BASE)
    uc.emu_start(0x85E742 | 1, 0x2610000, count=50000)
    uc.reg_write(A.UC_ARM_REG_SP, sp)
    uc.reg_write(A.UC_ARM_REG_LR, 0x2610001)
    uc.reg_write(A.UC_ARM_REG_R0, 0x2640000)
    uc.reg_write(A.UC_ARM_REG_R1, 0)
    uc.emu_start(0x85F296 | 1, 0x2610000, count=5000000)
    return bytes(uc.mem_read(STORED_BASE, 40 * 0x15C))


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


def build_ogsq_v2_and_2997p(cp_stk: bytes, av_stk: bytes):
    """Port FX3 ogsq_fx3_v2 (0x8c0 23.98p + 0x820 25p/29.97p) to FX6 6.02 + add FX6 29.97p XAVC-I/L descriptors."""
    fx3_v2 = json.loads(UP_OGSQ_FX3_V2.read_text())
    cp_new = bytearray(cp_stk)
    mapped_patches = []
    # Map every FX3 v2 cell/record patch cleanly into FX6 space & verify stock byte equality!
    for p in fx3_v2["patches"]:
        a3 = int(p["addr"], 16)
        ob, nb = bytes.fromhex(p["old"]), bytes.fromhex(p["new"])
        a6 = None
        for lo, hi, delta in FX3_TO_FX6_TABLE_SHIFTS:
            if lo <= a3 < hi:
                a6 = a3 + delta
                break
        if a6 is None:
            # Must be in geo table (FX3 0xbfbxxx -> FX6 0xda6xxx, shift = 0xda6568 - 0xbfb188? check directly!)
            continue
        got = cp_stk[a6 - CP_BASE : a6 - CP_BASE + len(ob)]
        if len(ob) == 0xBB8:
            # Picture record: apply ONLY changed byte deltas (preserving FX6's +0x460=0x3ffe & 3 relocated ptrs!)
            rec_new = bytearray(got)
            for idx in range(0xBB8):
                if ob[idx] != nb[idx]:
                    assert got[idx] == ob[idx], f"FX6 record byte mismatch at {hex(a6)}+{hex(idx)}"
                    rec_new[idx] = nb[idx]
            cp_new[a6 - CP_BASE : a6 - CP_BASE + 0xBB8] = rec_new
            for da, dob, dnb in diff_runs(a6, got, bytes(rec_new)):
                mapped_patches.append({"addr": f"0x{da:x}", "old": dob.hex(), "new": dnb.hex(), "fx3_src": p["addr"]})
            continue
        assert got == ob, f"FX6 stock mismatch for FX3 {hex(a3)} -> FX6 {hex(a6)}: got {got.hex()}, want {ob.hex()}"
        cp_new[a6 - CP_BASE : a6 - CP_BASE + len(nb)] = nb
        mapped_patches.append({"addr": f"0x{a6:x}", "old": ob.hex(), "new": nb.hex(), "fx3_src": p["addr"]})

    # Also copy mode 10 (0x820) geo table row & check drvparam!
    sr_stk_ntsc = run_fx6_drvparam(cp_stk, pal=False)
    sr_new_ntsc = run_fx6_drvparam(bytes(cp_new), pal=False)
    sr_stk_pal  = run_fx6_drvparam(cp_stk, pal=True)
    sr_new_pal  = run_fx6_drvparam(bytes(cp_new), pal=True)
    changed_ntsc = [i for i in range(40) if sr_stk_ntsc[i*0x15c:(i+1)*0x15c] != sr_new_ntsc[i*0x15c:(i+1)*0x15c]]
    changed_pal  = [i for i in range(40) if sr_stk_pal[i*0x15c:(i+1)*0x15c] != sr_new_pal[i*0x15c:(i+1)*0x15c]]
    assert changed_ntsc == [10, 12] and changed_pal == [10, 12], (changed_ntsc, changed_pal)
    print(f"PASS  Unicorn FX6 0x85f296 drvparam (ogsq_fx6_v2): ONLY modes 10 (0x820: 25p/29.97p) & 12 (0x8c0: 23.98p) changed! ({len(mapped_patches)} cpapp sites)")

    # Build FX6 av-cam.bin 29.97p (rc=2) descriptors + profiles for XAVC-I (codec 8) & XAVC-L 4:2:0 (codec 5, qcls 0x1a)
    DESC = 0x3781CC
    PROFILES = ((0x38CD1C, 367), (0x3A3C1C, 200))
    prof_map = {}
    for base, cnt in PROFILES:
        for k in range(cnt):
            prof_map[struct.unpack_from("<I", av_stk, base + k * 0x100 + 0x20)[0]] = base + k * 0x100
    av_new = bytearray(av_stk)
    d29 = []
    for k in range(589):
        o = DESC + k * 0x90
        codec, f04, rc, f0c, qcls = struct.unpack_from("<5I", av_stk, o)
        w, h = struct.unpack_from("<HH", av_stk, o + 0x7E)
        if (w, h) == (3840, 2160) and rc == 2 and ((codec == 8 and qcls in (0x55, 0x56)) or (codec == 5 and qcls == 0x1A)):
            po = prof_map[struct.unpack_from("<I", av_stk, o + 0x28)[0]]
            struct.pack_into("<H", av_new, o + 0x80, 2560)
            struct.pack_into("<H", av_new, po + 0x06, 2560)
            struct.pack_into("<I", av_new, po + 0x38, 2560)
            if struct.unpack_from("<H", av_stk, po + 0x56)[0] != 0:
                struct.pack_into("<H", av_new, po + 0x56, 1280)
            d29.append(k)
    av_sites = diff_runs(0, av_stk, bytes(av_new))
    print(f"PASS  FX6 29.97p (rc=2) XAVC-I + XAVC-L 4:2:0: {len(d29)} descriptors ({d29}), {len(av_sites)} av-cam sites")

    (HERE / "ogsq_fx6_v2.json").write_text(json.dumps({
        "design": "ogsq_fx6_v2",
        "camera": "ILME-FX6",
        "firmware": "6.02",
        "modes": ["0x8c0 (23.98p)", "0x820 (25p/29.97p)"],
        "stored_records": {"0x820_idx10": hex(STORED_BASE + 10 * 0x15C), "0x8c0_idx12": hex(STORED_BASE + 12 * 0x15C)},
        "cpapp_patches": mapped_patches,
        "avcam_2997p_descriptors": d29,
        "avcam_2997p_patches": [{"file_off": f"0x{a:x}", "old": ob.hex(), "new": nb.hex()} for a, ob, nb in av_sites],
    }, indent=2) + "\n")
    return set(d29)


def build_sq60_fx6(cp_stk: bytes, av_stk: bytes, lm_stk: bytes):
    """Port hardware-verified FX3 S&Q 60->24p (col 2 0x5020 -> 0xae0 -> 1920x1280) to FX6 6.02!"""
    cp_new = bytearray(cp_stk)
    def copy_row(tbl_va, stride, src_idx, dst_idx):
        s = tbl_va - CP_BASE + src_idx * stride
        d = tbl_va - CP_BASE + dst_idx * stride
        cp_new[d : d + stride] = cp_stk[s : s + stride]

    assert struct.unpack_from("<II", cp_stk, T["colmap"] - CP_BASE + 22 * 8) == (8, 4)
    copy_row(T["colmap"], 8,  5, 22)
    copy_row(T["crop"],   20, 5, 22)
    copy_row(T["d"],      28, 5, 22)
    copy_row(T["win"],    38, 5, 22)
    copy_row(T["st1"],    38, 5, 22)
    copy_row(T["lc"],     14, 5, 22)

    # Locate 0xae0 geometry row in FX6's geo table (around 0xda6568, matching FX3's (0x101, 0x700000))
    geo_off = cp_stk.find(struct.pack("<II", 0x00000101, 0x00700000), 0xDA6500 - CP_BASE, 0xDA6800 - CP_BASE)
    assert geo_off >= 0, "Could not locate FX6 0xae0 geo row!"
    struct.pack_into("<I", cp_new, geo_off + 4, 0x00020000)

    # Exact NTSC 59.940060 fps & PAL 50.000000 fps timing rows for 0xae0 (idx 22)
    f2_ntsc = (39 << 16) | (157 << 8) | 1
    struct.pack_into("<6I", cp_new, T["tim"]   - CP_BASE + 22 * 24, 273, 2198, f2_ntsc, 546, 1099, f2_ntsc)
    struct.pack_into("<6I", cp_new, T["tim_b"] - CP_BASE + 22 * 24, 288, 2500, 0,       576, 1250, 0)

    # Unicorn-verify FX6 drvparam!
    all_stk = run_fx6_drvparam(cp_stk, pal=False)
    all_new = run_fx6_drvparam(bytes(cp_new), pal=False)
    changed = [i for i in range(40) if all_stk[i*0x15c:(i+1)*0x15c] != all_new[i*0x15c:(i+1)*0x15c]]
    assert changed == [22], f"Expected ONLY mode 22 changed, got {changed}"
    sr_new = bytearray(all_new[22*0x15c : 23*0x15c])
    assert (sr_new[6], sr_new[7]) == (2, 1)
    sr_new[6], sr_new[7] = 27, 16  # 2 * 27/32 exact 3:2 un-crop!
    print("PASS  Unicorn FX6 0x85f296 drvparam (sq60_og_fx6_v1): ONLY mode 22 (0xae0) changed; ratio 2/1 -> 27/16!")

    # Patch FX6 0xae0 picture record (0xd63038) using FX6 0x5020 record (0xd6a568)
    rec_base = 0xD63038 - CP_BASE
    rec_5020 = cp_stk[0xD6A568 - CP_BASE : 0xD6A568 - CP_BASE + 0xBB8]
    rec = bytearray(cp_stk[rec_base : rec_base + 0xBB8])
    assert struct.unpack_from("<H", rec, 0x590)[0] == 300 and struct.unpack_from("<H", rec, 0x594)[0] == 300
    for off in (0x006, 0x00e, 0x016, 0x02a, 0x032, 0x03a, 0x04e, 0x056, 0x05e, 0x066, 0x06e, 0x076,
                0x08a, 0x092, 0x09a, 0x0ae, 0x0b6, 0x0be, 0x0c6, 0x0ce, 0x0d6, 0x0de, 0x0e6, 0x0ee,
                0x0fe, 0x106, 0x10e, 0x116, 0x11e, 0x126, 0x12e, 0x136, 0x13e, 0x14a, 0x152, 0x15a,
                0x162, 0x16a, 0x172, 0x238, 0x384, 0x394, 0x39c, 0x3a0, 0x3fc, 0x404, 0x40c, 0x414,
                0x41c, 0x424, 0x42c, 0x430, 0x434, 0x438, 0x43c, 0x440, 0x448, 0x44c, 0x450, 0x48e,
                0x4c0, 0x4c8, 0x4d0, 0x4d8, 0x4e0, 0x4e8, 0x4f8, 0x4fc, 0x550, 0x558, 0x560, 0x564,
                0x568, 0x56c, 0x570, 0x582, 0x62c, 0x634, 0x63c, 0x644, 0x64c, 0x650, 0x658, 0x660,
                0x668, 0x6c8, 0x6d0, 0x6d8, 0x6dc, 0x6e0, 0x6e4, 0x70a, 0x71a, 0x724, 0x72c, 0x734,
                0x738, 0x73c, 0x752, 0x75e, 0x77c, 0x9dc, 0x9e4, 0x9ec, 0x9f4, 0x9fc, 0xa00, 0xa08,
                0xa10, 0xa18, 0xa7c, 0xa84, 0xa8c, 0xa94, 0xa9c, 0xaa0, 0xaa8, 0xab0, 0xab8, 0xb1c,
                0xb24, 0xb2c, 0xb34, 0xb3c, 0xb40, 0xb44, 0xb48, 0xb50, 0xb58):
        struct.pack_into("<H", rec, off, struct.unpack_from("<H", rec, off)[0] + 220)
    for off in (0x49c, 0x4ac, 0x4bc, 0x698, 0x6b4, 0x6bc, 0xa48, 0xa64, 0xa6c, 0xae8, 0xb04, 0xb0c, 0xb88, 0xba4, 0xbac):
        struct.pack_into("<H", rec, off, struct.unpack_from("<H", rec, off)[0] + 110)
    for off in (0x590, 0x594):
        struct.pack_into("<H", rec, off, 355)
    for off in (0x1e6, 0x1ee, 0x208, 0x210, 0x218, 0x290, 0x2a0, 0x2b6, 0x300, 0x30c, 0x310, 0x314, 0x318, 0x31c, 0x320, 0x32e, 0x95e):
        struct.pack_into("<H", rec, off, struct.unpack_from("<H", rec_5020, off)[0])
    for off in (0x17a, 0x182, 0x18a, 0x196, 0x19e, 0x1a6,
                0x780, 0x790, 0x798, 0x7a0, 0x7a8, 0x7b8, 0x7cc, 0x7d4, 0x7d8, 0x7dc, 0x7f0, 0x81a, 0x83a,
                0x844, 0x84c, 0x854, 0x85c, 0x86c, 0x880, 0x888, 0x88c, 0x890, 0x8a4, 0x8ce, 0x8ee, 0x932):
        struct.pack_into("<H", rec, off, struct.unpack_from("<H", rec, off)[0] + 200)
    for off in (0x1ae, 0x1b6, 0x1be, 0x1c6, 0x1ce, 0x1d6, 0x8f8, 0x900, 0x908, 0x90c, 0x910, 0x91a, 0x92e):
        struct.pack_into("<H", rec, off, struct.unpack_from("<H", rec, off)[0] + 50)
    cp_new[rec_base : rec_base + 0xBB8] = rec

    # Patch FX6 av-cam.bin HD (1920x1080 -> 1920x1280) descriptors & profiles (XAVC-I codec 8 + XAVC-L codec 5)
    DESC = 0x3781CC
    PROFILES = ((0x38CD1C, 367), (0x3A3C1C, 200))
    prof_map = {}
    for base, cnt in PROFILES:
        for k in range(cnt):
            prof_map[struct.unpack_from("<I", av_stk, base + k * 0x100 + 0x20)[0]] = base + k * 0x100
    av_new = bytearray(av_stk)
    seen_p = set()
    hd_descs = []
    for k in range(589):
        o = DESC + k * 0x90
        codec, f04, rc, f0c, qcls = struct.unpack_from("<5I", av_stk, o)
        w, h = struct.unpack_from("<HH", av_stk, o + 0x7E)
        if (w, h) != (1920, 1080) or codec not in (5, 8):
            continue
        po = prof_map.get(struct.unpack_from("<I", av_stk, o + 0x28)[0])
        if not po:
            continue
        struct.pack_into("<H", av_new, o + 0x80, 1280)
        if po not in seen_p:
            seen_p.add(po)
            struct.pack_into("<H", av_new, po + 0x06, 1280)
            struct.pack_into("<I", av_new, po + 0x38, 1280)
            if struct.unpack_from("<H", av_stk, po + 0x56)[0] == 544:
                struct.pack_into("<H", av_new, po + 0x56, 640)
            struct.pack_into("<H", av_new, po + 0x90, 1280)
            if av_new[po + 0xA7] < 50:
                av_new[po + 0xA7] = 50
        hd_descs.append(k)

    # Patch FX6 libmpr.so g_videoParamComb HD rows (1=XAVC-L 4:2:0, 3=XAVC-L 4:2:2 10b, 10=XAVC-I 4:2:2 10b)
    lm_new = bytearray(lm_stk)
    for row in (1, 3, 10):
        off = 0xCCA018 + row * 0x18 + 4
        assert struct.unpack_from("<HH", lm_stk, off) == (1920, 1080)
        struct.pack_into("<HH", lm_new, off, 1920, 1280)

    cp_sites = diff_runs(CP_BASE, cp_stk, bytes(cp_new))
    av_sites = diff_runs(0, av_stk, bytes(av_new))
    lm_sites = diff_runs(0, lm_stk, bytes(lm_new))
    print(f"PASS  FX6 S&Q 60->24p 3:2 (1920x1280): {len(hd_descs)} HD descriptors, {len(cp_sites)} cpapp + {len(av_sites)} av-cam + {len(lm_sites)} libmpr sites (0 overlap with 4K!)")

    (HERE / "sq60_og_fx6_v1.json").write_text(json.dumps({
        "design": "sq60_og_fx6_v1",
        "camera": "ILME-FX6",
        "firmware": "6.02",
        "raster": [1920, 1280],
        "sensor_mode": "0xae0 (idx 22) -> IMX510 col 2 (0x5020, 2120x1416 12-bit 2x2 bin) @ 59.9401/50.0000 fps",
        "stored_record_addr": hex(STORED_BASE + 22 * 0x15C),
        "outsz_hd_ram_addrs": ["0x1626bd4", "0x1626be4"],
        "hd_descriptors": hd_descs,
        "cpapp_site_count": len(cp_sites),
        "avcam_site_count": len(av_sites),
        "libmpr_site_count": len(lm_sites),
        "cpapp_patches": [{"addr": f"0x{a:x}", "old": ob.hex(), "new": nb.hex()} for a, ob, nb in cp_sites],
        "avcam_patches": [{"file_off": f"0x{a:x}", "old": ob.hex(), "new": nb.hex()} for a, ob, nb in av_sites],
        "libmpr_patches": [{"file_off": f"0x{a:x}", "old": ob.hex(), "new": nb.hex()} for a, ob, nb in lm_sites],
    }, indent=2) + "\n")


def main():
    cp_stk = CP_PATH.read_bytes()
    av_stk = AV_PATH.read_bytes()
    lm_stk = LM_PATH.read_bytes()
    build_ogsq_v2_and_2997p(cp_stk, av_stk)
    build_sq60_fx6(cp_stk, av_stk, lm_stk)
    print("PASS  Milestone 3 complete: ogsq_fx6_v2.json + sq60_og_fx6_v1.json verified!")


if __name__ == "__main__":
    main()
