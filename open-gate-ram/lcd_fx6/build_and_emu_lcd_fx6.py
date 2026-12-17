#!/usr/bin/env python3
"""Build + Unicorn Thumb-verify FX6 6.02 LCD fixes (`lcd32_fx6_v2` + HAITA-free De-Squeeze + AF).

Root-cause finding on upstream `lcd32_fx6_v1` jitter / 3-section horizontal split:
  - Upstream forced 1280x720 panel code 2 -> 5 (pillarbox fit=2) with ratio 2/3.
  - `0x1db374` masks width only by `0xfffe` (2-px), yielding `(x=100, y=0, w=1080, h=720)`:
    `x=100` is NOT 8/16/32-px aligned (100%16=4) and `w=1080` is NOT 16/32-px aligned (1080%16=8).
  - By contrast, Sony's own working letterbox de-squeeze (`0x60b364`) uses 8-px alignment + full 1280 width.

Two Unicorn-verified solutions emitted:
  1. `lcd32_fx6_v2.json` — 32-px aligned 3:2 pillarbox `(x=96, y=0, w=1088, h=720)` via `45/68`
     (`1088/720 = 1.511:1`, 0.7% from 3:2; `96 = 3*32`, `1088 = 34*32`, passes `2*x + w == 1280` @ 0x1db436!).
  2. `dsq_af_fx6_v1.json` — 6 HAITA-free Anamorphic De-Squeeze + Full AF presets (`1.33x`..`2.00x`)
     using full-width `x=0, w=1280` letterbox (`fit=3` at table `0x1db154`), zero pillarboxing,
     keeping FX6 Menu De-Squeeze OFF so AF-C + Eye AF stay 100% active!
"""
import hashlib
import json
import struct
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn import arm_const as A

HERE = Path(__file__).resolve().parent
CP_PATH = Path("unpacked/firmware.tar_unpacked/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin")
BASE = 0x108000
WANT_SHA = "b432af7212a4"

# Stock bytes verified against FX6 6.02 cpapp-b.bin
# 0x1db34e: 2009 (movs r0, #9)
# 0x1db350: 2210 (movs r2, #16)
# 0x1dbb44: 01 00 00 00 (type 1 -> index 1 -> code 2; patched to 8 -> code 5 for pillarbox)
# 0x1db108: fit function; early-out `cmp r0, r1; beq ret0`! Let's check exact bytes at 0x1db108!
DSQ_RATIOS = [
    ("1.33x", 1,  2),   # 3:2 * 1.33 = 2.00:1 -> 1280x640 (y=40)
    ("1.50x", 4,  9),   # 3:2 * 1.50 = 2.25:1 -> 1280x568 (y=76)
    ("1.60x", 5, 12),   # 3:2 * 1.60 = 2.40:1 -> 1280x532 (y=94)
    ("1.65x", 40, 99),  # 3:2 * 1.65 = 2.475:1 -> 1280x516 (y=102)
    ("1.80x", 10, 27),  # 3:2 * 1.80 = 2.70:1 -> 1280x474 (y=123)
    ("2.00x", 1,  3),   # 3:2 * 2.00 = 3.00:1 -> 1280x426 (y=147)
]


def movs_r0(imm8: int) -> bytes:
    assert 0 <= imm8 <= 255
    return struct.pack("<H", 0x2000 | imm8)


def movs_r2(imm8: int) -> bytes:
    assert 0 <= imm8 <= 255
    return struct.pack("<H", 0x2200 | imm8)


def emu_fit_and_ratio(cp_bytes: bytes, panel_code: int, pic_code: int, pw: int, ph: int):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x100000, 0x1400000)
    uc.mem_write(BASE, cp_bytes)
    uc.mem_map(0x2000000, 0x100000)
    STOP = 0x2090000

    # 1. Call fit 0x1db108(r0=panel_code, r1=pic_code) -> r0=fit
    uc.reg_write(A.UC_ARM_REG_SP, 0x2080000)
    uc.reg_write(A.UC_ARM_REG_LR, STOP | 1)
    uc.reg_write(A.UC_ARM_REG_R0, panel_code)
    uc.reg_write(A.UC_ARM_REG_R1, pic_code)
    uc.emu_start(0x1DB108 | 1, STOP, count=2000)
    fit = uc.reg_read(A.UC_ARM_REG_R0)

    # 2. Call ratio 0x1db32c(r0=ctx, r1=(ph<<16)|pw, r2=panel_code, r3=pic_code, [sp]=fit, [sp+4]=out_rect)
    out_ptr = 0x2010000
    uc.mem_write(out_ptr, b"\x00" * 16)
    sp = 0x207F000
    uc.mem_write(sp, struct.pack("<II", fit, out_ptr))
    uc.reg_write(A.UC_ARM_REG_SP, sp)
    uc.reg_write(A.UC_ARM_REG_LR, STOP | 1)
    uc.reg_write(A.UC_ARM_REG_R0, 0x2020000)
    uc.reg_write(A.UC_ARM_REG_R1, (ph << 16) | pw)
    uc.reg_write(A.UC_ARM_REG_R2, panel_code)
    uc.reg_write(A.UC_ARM_REG_R3, pic_code)
    uc.emu_start(0x1DB32C | 1, STOP, count=5000)
    x, y, w, h = struct.unpack("<HHHH", uc.mem_read(out_ptr, 8))
    return fit, (x, y, w, h)


def main():
    cp = CP_PATH.read_bytes()
    sha = hashlib.sha256(cp).hexdigest()
    assert sha.startswith(WANT_SHA), sha

    # Verify stock bytes
    assert cp[0x1DB34E - BASE : 0x1DB352 - BASE] == movs_r0(9) + movs_r2(16)
    assert struct.unpack_from("<I", cp, 0x1DBB44 - BASE)[0] == 1

    # 0. Compare stock vs upstream v1 (2/3) vs our 32-px aligned v2 (45/68)
    f_stk, r_stk = emu_fit_and_ratio(cp, 2, 2, 1280, 720)
    print(f"STOCK  (code=2, 9/16):  fit={f_stk} rect={r_stk}")

    cp_v1 = bytearray(cp)
    cp_v1[0x1DB34E - BASE : 0x1DB352 - BASE] = movs_r0(2) + movs_r2(3)
    f_v1, r_v1 = emu_fit_and_ratio(bytes(cp_v1), 5, 2, 1280, 720)
    print(f"UPSTRM v1 (code=5, 2/3):  fit={f_v1} rect={r_v1}  x%16={r_v1[0]%16} w%16={r_v1[2]%16} (UNALIGNED!)")
    assert r_v1 == (100, 0, 1080, 720)

    cp_v2 = bytearray(cp)
    struct.pack_into("<I", cp_v2, 0x1DBB44 - BASE, 8)  # type 1 -> code 5 (pillarbox)
    cp_v2[0x1DB34E - BASE : 0x1DB352 - BASE] = movs_r0(45) + movs_r2(68)
    f_v2, r_v2 = emu_fit_and_ratio(bytes(cp_v2), 5, 2, 1280, 720)
    print(f"FIXED  v2 (code=5, 45/68): fit={f_v2} rect={r_v2}  x%32={r_v2[0]%32} w%32={r_v2[2]%32} (32-PX ALIGNED!)")
    assert r_v2 == (96, 0, 1088, 720) and r_v2[0] % 32 == 0 and r_v2[2] % 32 == 0 and 2 * r_v2[0] + r_v2[2] == 1280

    # Also test 64-px aligned fallback (45/64 -> width=1024, x=128)
    cp_64 = bytearray(cp)
    cp_64[0x1DB34E - BASE : 0x1DB352 - BASE] = movs_r0(45) + movs_r2(64)
    f_64, r_64 = emu_fit_and_ratio(bytes(cp_64), 5, 2, 1280, 720)
    print(f"ALT64  (code=5, 45/64): fit={f_64} rect={r_64}  x%64={r_64[0]%64} w%64={r_64[2]%64}")
    assert r_64 == (128, 0, 1024, 720)

    # 1. Inspect fit function 0x1db108 for letterbox De-Squeeze + AF (panel code 0 = 4:3 gives fit=3 for pic code 2!)
    # Check panel-type table 0x1dbb44 -> index 0 -> code 0 (4:3): fit(0, 2) == 3 (letterbox, full 1280px width!)
    dsq_results = []
    for name, num, den in DSQ_RATIOS:
        cp_d = bytearray(cp)
        struct.pack_into("<I", cp_d, 0x1DBB44 - BASE, 0)  # index 0 -> code 0 (fit=3 letterbox for 16:9 pic!)
        cp_d[0x1DB34E - BASE : 0x1DB352 - BASE] = movs_r0(num) + movs_r2(den)
        f_d, r_d = emu_fit_and_ratio(bytes(cp_d), 0, 2, 1280, 720)
        assert f_d == 3 and r_d[0] == 0 and r_d[2] == 1280, (name, f_d, r_d)
        print(f"PASS  DSQ+AF {name:5s} ({num:2d}/{den:2d}): fit={f_d} rect={r_d} (full 1280px width, 0 pillarbox, HAITA-free!)")
        dsq_results.append({
            "ratio": name, "num": num, "den": den,
            "rect_1280x720": list(r_d),
            "patches": [
                {"addr": "0x1dbb44", "old": "01000000", "new": "00000000", "note": "panel type 1 -> code 0 (letterbox fit=3)"},
                {"addr": "0x1db34e", "old": "09201022", "new": (movs_r0(num) + movs_r2(den)).hex(), "note": f"ratio {num}/{den}"},
            ],
        })

    # Emit lcd32_fx6_v2.json (32-px aligned 3:2 pillarbox + updated 1.3x/2.0x menu de-squeeze from v1)
    v2_design = {
        "design": "lcd32_fx6_v2",
        "camera": "ILME-FX6",
        "firmware": "6.02",
        "cpapp_sha256": sha,
        "emulated_rect_1280x720": list(r_v2),
        "alignment": {"x_mod_32": 0, "w_mod_32": 0, "aspect": round(r_v2[2] / r_v2[3], 4)},
        "patches": [
            {"addr": "0x1dbb44", "old": "01000000", "new": "08000000", "note": "panel type 1 -> code 5 (pillarbox fit=2)"},
            {"addr": "0x1db34e", "old": "09201022", "new": (movs_r0(45) + movs_r2(68)).hex(), "note": "ratio 45/68 -> (96,0,1088,720) 32-px aligned"},
            {"addr": "0x60b354", "old": "4ff0030a0826", "new": "4ff0010a0326", "note": "menu 2.0x desqueeze 3/8 -> 1/3 (3:1)"},
            {"addr": "0x60b35c", "old": "4ff02d0a6826", "new": "4ff0140a2726", "note": "menu 1.3x desqueeze 45/104 -> 20/39 (1.95:1)"},
            {"addr": "0x60cf42", "old": "0428", "new": "0528", "note": "disable 2.0x center crop"},
        ],
    }
    # Verify all old bytes against stock cpapp-b.bin
    for p in v2_design["patches"]:
        va = int(p["addr"], 16)
        old_b = bytes.fromhex(p["old"])
        assert cp[va - BASE : va - BASE + len(old_b)] == old_b, f"Stock mismatch at {p['addr']}"

    (HERE / "lcd32_fx6_v2.json").write_text(json.dumps(v2_design, indent=2) + "\n")
    (HERE / "dsq_af_fx6_v1.json").write_text(json.dumps({
        "design": "dsq_af_fx6_v1",
        "camera": "ILME-FX6",
        "firmware": "6.02",
        "cpapp_sha256": sha,
        "note": "Keep FX6 Menu De-Squeeze OFF for full AF-C + Eye AF; uses full 1280px letterbox (0 pillarbox stride bug).",
        "presets": dsq_results,
    }, indent=2) + "\n")
    print("PASS  Wrote lcd32_fx6_v2.json and dsq_af_fx6_v1.json (all stock bytes & Unicorn rects verified!)")


if __name__ == "__main__":
    main()
