# Sony ILME-FX6 (Ver. 6.02) — Offline Research & Unicorn Verification Summary

All four offline milestones are built and verified in **real Unicorn AArch64 + ARM/Thumb emulation** against unpacked Sony ILME-FX6 Ver. `6.02` (`BODYDATA.DAT` SHA-256 `dbb814d5...`). **Zero flash writes** — designed for strictly volatile RAM-only testing on work FX6 bodies (10s battery pull restores 100% stock).

---

## Maximum Open Gate Resolution Ceiling on FX6 Ver. 6.02

Physical IMX510 active pixel array: **`4240 × 2832`** (`12.01 MP`). Unlike FX3 (`1.25 B/px` EBC), FX6 fills coprocessor DMM `key=0x3f1` (`106,954,752 B` parent arena `key=0x39`) at **`1.5 B/px`**, which creates two clear maximum-resolution winners:

| Raster | Pixels | Dual-Core `h/2 % 16` | FX6 DMM `0x3f1` @ `1.5 B/px` | XAVC-I CD Est. / `100.8 MB` | H.264 Level | Verdict |
| :--- | ---: | :---: | :--- | ---: | :---: | :--- |
| `3840×2560` | 9.83M | ✅ (`1280`) | `14.06 MiB × 7` (`3.6 MB` spare) | `46.5 MB` | 6.0 | Proven 3.8K baseline (plays back in-camera!) |
| `4032×2688` | 10.84M | ✅ (`1344`) | `15.50 MiB × 6` (`9.2 MB` spare) | `51.2 MB` | 6.0 | Exact 3:2, 64px aligned, 6 DMM slots |
| `4096×2720` | 11.14M | ✅ (`1360`) | `15.94 MiB × 6` (`6.5 MB` spare) | `52.7 MB` | 6.0 | DCI-width 4.1K, 6 DMM slots |
| **`4224×2784`** | **11.76M** | **✅ (`1392`)** | **`16.82 MiB × 6` (`1.08 MB` spare)** | **`55.6 MB`** | **6.0** | **🏆 Highest 6-slot DMM Open Gate (99.6%×98.3% IMX510)** |
| **`4224×2816`** | **11.89M** | **✅ (`1408`)** | **`17.02 MiB × 5` (`17.3 MB` spare)** | **`56.2 MB`** | **6.0** | **🏆 True 1:1 optical exact 3:2 ceiling (misses 6 slots by only 96 KB!)** |
| `4240×2816` | 11.94M | ✅ (`1408`) | `17.08 MiB × 5` (`17.0 MB` spare) | `56.5 MB` | 6.0 | +16px wide (non-64px, 5 slots) |
| `4240×2832` | 12.01M | ❌ (`1416 % 16 = 8`) | `17.18 MiB × 5` | — | 6.0 | **REJECTED** — fails dual-core 16-px macroblock split |

**Bottom line on resolution:**
- **Absolute optical & dual-core ceiling:** **`4224 × 2816`** (exact 3:2, 64px aligned, 99.6% of the IMX510 sensor, 5 DMM slots).
- **Highest 6-slot DMM safe fallback (if live FX6 hardware requires ≥6 `0x3f1` buffers):** **`4224 × 2784`** (99.6%×98.3% of sensor, 6 full DMM slots with `1.08 MB` spare).
- Both verified in Unicorn across `av-cam.bin` (`clip_code=16`, `unit_type=4` pools `0x474`/`0x47a`/`0x477`, 12 XAVC-I descriptors at 23.98p/25p/29.97p, Level `6.0`) and `libmpr.so` MXF picture descriptor (`0x612dec` — writes exact 4.2K MXF headers while leaving DCI `4096×2160` untouched!).

---

## All Four Verified Milestones

1. **In-Camera 3:2 Playback (`playback_fx6/`):**
   - Script: `playback_fx6/build_and_emu_fx6.py` → **`playback_fx6/avdec32_fx6_v1.json`** (`9` code words + `1` data sentinel @ `0xb9514c`).
   - Unicorn AArch64 PASS: `3840×2560` & `1920×1280` route to 4K pools (`0x369`, `0x488`) with 10-bit OutputFormat `14→13` (5/4 EBC `12.29 MB <= 13.27 MB`) and `ycCompress 6→5`; `3840×2160`, `4096×2160`, `1920×1080`, and `7680×4320` unaffected.
2. **LCD 3-Band / Jitter Fix + De-Squeeze + AF (`lcd_fx6/`):**
   - Script: `lcd_fx6/build_and_emu_lcd_fx6.py` → **`lcd_fx6/lcd32_fx6_v2.json`** & **`lcd_fx6/dsq_af_fx6_v1.json`**.
   - Root cause isolated: upstream `2/3` pillarbox produced `(x=100, y=0, w=1080, h=720)` where `x%16=4` and `w%16=8`.
   - Unicorn Thumb PASS: `45/68` gives exact **32-px aligned `(96, 0, 1088, 720)`** (`1.511:1`, 0.7% from 3:2, `2*96+1088=1280`), plus **6 `HAITA`-free Anamorphic De-Squeeze + AF presets** (`1.33×`..`2.00×`) using full-width `1280px` letterbox (`fit=3`, zero pillarboxing!).
3. **25p / 29.97p (`0x820`) + S&Q 60→24p Full-Frame 3:2 (`rates_sq60_fx6/`):**
   - Script: `rates_sq60_fx6/build_and_emu_rates_sq60_fx6.py` → **`rates_sq60_fx6/ogsq_fx6_v2.json`** & **`rates_sq60_fx6/sq60_og_fx6_v1.json`**.
   - Unicorn Thumb PASS (`0x85f296` `drvparam`): `ogsq_fx6_v2` cleanly modifies ONLY modes `10 (0x820)` & `12 (0x8c0)` (`412` cpapp + `6` 29.97p XAVC-I/L descriptors); `sq60_og_fx6_v1` routes `0xae0` (`idx 22`) to IMX510 `col 2` (`0x5020`, `2120×1416` 12-bit) @ `59.9401 / 50.0000 fps` → **`1920×1280`** (`38` HD descriptors, zero overlap with 4K!).
4. **Native 4.2K XAVC-I 10-bit 4:2:2 MXF (`maxres_fx6/`):**
   - Script: `maxres_fx6/build_and_emu_maxres_fx6.py` → **`maxres_fx6/ceiling_audit.json`**, **`maxres_fx6/ogfile_4224x2816_5slot_xavci_fx6_v1.json`**, **`maxres_fx6/ogfile_4224x2784_6slot_xavci_fx6_v1.json`**.
5. **Higher-Res 3.8K / 4.2K S&Q `1–36 fps` (`rates_sq60_fx6/` — Proven `col 1` Silicon):**
   - Script: `rates_sq60_fx6/build_and_emu_4k_sq36_fx6.py` → **`sq36_38k_fx6_v1.json`** (XAVC-I=12 + XAVC-L=12, Unicorn 8/8 PASS), **`sq36_42k_2784_6slot_fx6_v1.json`** (Unicorn 5/5 PASS), **`sq36_42k_2816_5slot_fx6_v1.json`** (Unicorn 5/5 PASS).
6. **EXPERIMENTAL IMX510 `col 11` (`MODE_SEL=0x21`) 4-Byte Hardware Crop Unlock for 3.8K `60p` Open Gate + `60→24p` S&Q + `~10.5 ms` Rolling Shutter (`col11_60p_exp/` — TEST ON PERSONAL FX3 FIRST!):**
   - Script: `col11_60p_exp/build_and_emu_col11_60p.py` → **`col11_60p_38k_fx3_702_exp_v1.json`** & **`col11_60p_38k_fx6_602_exp_v1.json`**.
   - Found Sony's 496-register 12-column IMX510 SPI table (`FX6 0x010EA3A8`, `FX3 0x00F09F84`) and isolated the exact 4 crop registers distinguishing every `16:9` column from every `3:2` column: **`REG 0x0025` (`0x40→0x00`)**, **`REG 0x0048` (`0x01→0x00`)**, **`REG 0x0008` (`0x14→0x16`)**, **`REG 0x000a` (`0x0e→0x00`)**.
   - Unicorn PASS across real Sony SPI shadow-RAM loader (`FX3 0x858ede`, `FX6 0x85e3ba`), real Thumb `drvparam` (`FX3 0x859d64`, `FX6 0x85f296`), stock `v10` 10-bit `LINK_WORDS`, and FX6 AArch64 `av-cam.bin` 50p/59.94p + S&Q `60→24p` (Level `6.0`, XAVC-I=16 + XAVC-L=22 descriptors).
