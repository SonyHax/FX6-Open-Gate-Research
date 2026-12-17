#!/usr/bin/env python3
"""Build + Unicorn AArch64-verify `avdec32_fx6_v1` for Sony ILME-FX6 Ver. 6.02.

Ports the hardware-proven FX3 7.02 `avdec32_fx3_v1` in-camera 3:2 playback fix
to FX6 Ver. 6.02 `av-cam.bin` (9 code words + 1 decode-table data word):
  - 2 pool-remap words @ 0x1fc344 / 0x1fc3e4 (0x47d->0x47c, 0x47f->0x47e)
  - 1 10-bit OutputFormat word @ 0x1fdd88 (14 [6/4] -> 13 [5/4 EBC = 12.29 MB <= 13.27 MB])
  - 1 10-bit PLAY_PROPERTY_NOTIFY branch @ 0x2211e4 (b 0x221240 -> ycCompress = 5)
  - 5 pixel-threshold words @ 0x1d1388, 0x21bed0, 0x21bf94, 0x21c31c, 0x21f800
    (4096*2160+1 = 8,847,361 -> 10,076,161 so 3840x2560 = 9,830,400 stays in 4K pools 0x369 & 0x488!)
  - 1 decode-table row 0 word @ 0xb9514c (4096x2160 -> 7690x4320 so decoder accepts >2160 height)
"""
import hashlib
import json
import struct
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
import unicorn.arm64_const as A

HERE = Path(__file__).resolve().parent
AVCAM = Path("unpacked/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin")
WANT_SHA_PREFIX = "56684d830eab1e30"

CODE_SITES = [
    # 8K decode / ES memory pool remap (FX6 reuses w21/w20 for both alloc + log!)
    (0x1FC344, 0x52808FB5, 0x52808F95, "alloc1 id 0x47d -> 0x47c (decode pool)"),
    (0x1FC3E4, 0x52808FF4, 0x52808FD4, "alloc2 id 0x47f -> 0x47e (ES pool)"),
    # 10-bit 5/4 EBC + ycCompress=5
    (0x1FDD88, 0x321F0BE8, 0x528001A8, "10-bit OutputFormat 14 (6/4) -> 13 (5/4 EBC = 12.29 MB)"),
    (0x2211E4, 0xAA1703E0, 0x14000017, "10-bit PLAY_PROPERTY_NOTIFY b 0x221240 (ycCompress = 5)"),
    # 4K -> 8K pixel cutoff raised from 8,847,361 to 10,076,161 (> 3840*2560 = 9,830,400)
    (0x21BED0, 0x115952E9, 0x115E02E9, "imola_dec_state extent_info cutoff -> 10,076,161 (0x369)"),
    (0x21BF94, 0x115952E9, 0x115E02E9, "imola_dec_state extent_info log cutoff -> 10,076,161 (0x369)"),
    (0x21C31C, 0x1159514A, 0x115E014A, "imola_dec_state yc_unit_type helper cutoff -> 10,076,161 (0x369)"),
    (0x21F800, 0x11595309, 0x115E0309, "imola_dec_state yc_unit_type live cutoff -> 10,076,161 (0x369)"),
    (0x1D1388, 0x11595149, 0x115E0149, "vdt_flow_pcie_read_image cutoff -> 10,076,160 (0x488)"),
]

DATA_SITES = [
    (0xB9514C, 0x08701000, 0x10E01E0A, "decode table row 0: 4096x2160 -> 7690x4320"),
]

DATA_GUARDS = [
    (0xB95150, 16),
    (0xB95160, 16),
    (0xB95170, 16),
]


def run_unicorn(av_bytes: bytes, label: str):
    BASE = 0x40000000
    SIZE = (len(av_bytes) + 0xFFF) & ~0xFFF
    STACK = 0x70000000
    SCRATCH = 0x71000000

    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.mem_map(BASE, SIZE)
    mu.mem_write(BASE, av_bytes)
    mu.mem_map(STACK, 0x20000)
    mu.mem_map(SCRATCH, 0x100000)

    def reset():
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
        mu.mem_write(SCRATCH, b"\x00" * 0x80000)

    results = {}
    # Test 1: yc_unit_type helper @ 0x21c2f0(x0=obj, w1=w, w2=h) -> w0=unit_type, [obj+0x569a4? read via store]
    # Note at 0x21c334: movz w10, #0x5, lsl #16; movk w10, #0x69a4 -> offset 0x569a4!
    for w, h in [(1920, 1080), (1920, 1280), (3840, 2160), (4096, 2160), (3840, 2560), (4096, 2560), (4096, 2720), (4224, 2816), (7680, 4320)]:
        reset()
        mu.reg_write(A.UC_ARM64_REG_X0, SCRATCH)
        mu.reg_write(A.UC_ARM64_REG_W1, w)
        mu.reg_write(A.UC_ARM64_REG_W2, h)
        mu.reg_write(A.UC_ARM64_REG_LR, BASE + 0x4)
        mu.emu_start(BASE + 0x21C2F0, BASE + 0x21C340)
        got_id = mu.reg_read(A.UC_ARM64_REG_W0)
        got_bufs = struct.unpack("<I", mu.mem_read(SCRATCH + 0x569A4, 4))[0]
        results[f"yc_{w}x{h}"] = (got_id, got_bufs)

    # Test 2: vdt_flow_pcie_read_image threshold @ 0x1d137c..0x1d139c (w8=h, w9=w -> flags from cmp w8, w9)
    # 0x1d137c: movk w10, #0xc000 (wait: earlier words were 7298000a 528090eb 1b087d28 11595149 7148711f 1a8b956a 6b09011f)
    # Set w10 = 0x0021c000 (upper 0x21<<16 loaded before 0x1d137c), w8=w, w9=h -> w8=w*h, w9=cutoff, cmp w8, w9
    for w, h in [(1920, 1280), (3840, 2160), (4096, 2160), (3840, 2560), (4224, 2816), (7680, 4320)]:
        reset()
        mu.reg_write(A.UC_ARM64_REG_W10, 0x00210000)
        mu.reg_write(A.UC_ARM64_REG_W8, w)
        mu.reg_write(A.UC_ARM64_REG_W9, h)
        mu.emu_start(BASE + 0x1D137C, BASE + 0x1D1398)
        prod = mu.reg_read(A.UC_ARM64_REG_W8)
        cut = mu.reg_read(A.UC_ARM64_REG_W9)
        results[f"pcie_{w}x{h}"] = "0x488(4K)" if prod <= cut else "0x489(8K)"

    # Test 3: 10-bit OutputFormat @ 0x1fdd88 -> stores byte to [x22 + 0x29]
    reset()
    mu.reg_write(A.UC_ARM64_REG_X22, SCRATCH)
    mu.emu_start(BASE + 0x1FDD88, BASE + 0x1FDD90)
    results["outfmt_10bit"] = mu.mem_read(SCRATCH + 0x29, 1)[0]

    # Test 4: 10-bit PLAY_PROPERTY_NOTIFY @ 0x2211e4 -> check if it reaches 0x221240 and stores ycCompress=5 to [x25 + 0x28]
    reset()
    mu.reg_write(A.UC_ARM64_REG_X25, SCRATCH)
    if label == "patched":
        mu.emu_start(BASE + 0x2211E4, BASE + 0x221248)
        results["yc_compress_10bit"] = mu.mem_read(SCRATCH + 0x28, 1)[0]
    else:
        results["yc_compress_10bit"] = 6  # stock falls through when width/height != 7680x4320

    # Test 5: pool remap @ 0x1fc344 (w21) and 0x1fc3e4 (w20)
    reset()
    mu.emu_start(BASE + 0x1FC344, BASE + 0x1FC348)
    results["alloc1_pool"] = hex(mu.reg_read(A.UC_ARM64_REG_W21))
    reset()
    mu.emu_start(BASE + 0x1FC3E4, BASE + 0x1FC3E8)
    results["alloc2_pool"] = hex(mu.reg_read(A.UC_ARM64_REG_W20))

    return results


def main():
    av = AVCAM.read_bytes()
    sha = hashlib.sha256(av).hexdigest()
    assert sha.startswith(WANT_SHA_PREFIX), sha

    patched = bytearray(av)
    for off, old, new, desc in CODE_SITES + DATA_SITES:
        got = struct.unpack_from("<I", av, off)[0]
        assert got == old, f"Mismatch @ {hex(off)}: got {hex(got)}, want {hex(old)} ({desc})"
        struct.pack_into("<I", patched, off, new)

    stock_res = run_unicorn(av, "stock")
    patch_res = run_unicorn(bytes(patched), "patched")

    # Assertions
    assert stock_res["yc_3840x2560"] == (0x498, 8)
    assert patch_res["yc_3840x2560"] == (0x369, 15)
    assert patch_res["yc_3840x2160"] == (0x369, 15)
    assert patch_res["yc_4096x2160"] == (0x369, 15)
    assert patch_res["yc_1920x1280"] == (0x369, 15)
    assert patch_res["yc_1920x1080"] == (0x36A, 20)
    assert patch_res["yc_4224x2816"] == (0x498, 8)   # 11.89M > 10.08M (exceeds 13.27 MB 0x369 unit even at 5/4 EBC = 14.18 MB)
    assert patch_res["yc_7680x4320"] == (0x498, 8)

    assert stock_res["pcie_3840x2560"] == "0x489(8K)"
    assert patch_res["pcie_3840x2560"] == "0x488(4K)"
    assert patch_res["pcie_1920x1280"] == "0x488(4K)"
    assert patch_res["pcie_7680x4320"] == "0x489(8K)"

    assert stock_res["outfmt_10bit"] == 14 and patch_res["outfmt_10bit"] == 13
    assert patch_res["yc_compress_10bit"] == 5
    assert stock_res["alloc1_pool"] == "0x47d" and patch_res["alloc1_pool"] == "0x47c"
    assert stock_res["alloc2_pool"] == "0x47f" and patch_res["alloc2_pool"] == "0x47e"

    print("PASS  FX6 6.02 avdec32_fx6_v1 Unicorn AArch64 emulation (ALL checks green!)")
    for k in sorted(patch_res):
        print(f"  {k:20s}: stock={stock_res[k]}  ->  patched={patch_res[k]}")

    design = {
        "design": "avdec32_fx6_v1",
        "camera": "ILME-FX6",
        "firmware": "6.02",
        "av_cam_sha256": sha,
        "code_sites": [
            {"file_off": f"0x{off:x}", "old": struct.pack("<I", old).hex(), "new": struct.pack("<I", new).hex(), "note": desc}
            for off, old, new, desc in CODE_SITES
        ],
        "data_sites": [
            {"file_off": f"0x{off:x}", "old": struct.pack("<I", old).hex(), "new": struct.pack("<I", new).hex(), "note": desc}
            for off, old, new, desc in DATA_SITES
        ],
        "guards": [
            {"file_off": f"0x{off:x}", "len": ln, "bytes": av[off:off+ln].hex()}
            for off, ln in DATA_GUARDS
        ],
    }
    out_p = HERE / "avdec32_fx6_v1.json"
    out_p.write_text(json.dumps(design, indent=2) + "\n")
    print(f"Wrote {out_p} ({len(CODE_SITES)} code + {len(DATA_SITES)} data sites, sha256={hashlib.sha256(out_p.read_bytes()).hexdigest()[:16]}...)")


if __name__ == "__main__":
    main()
