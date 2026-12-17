# Sony ILME-FX6 (Ver. 6.02) — 100% RAM-Only Custom Feature Suite

Complete source code, Unicorn-verified Open Gate / 3:2 Playback / 4.2K MXF designs, and hardened USB launchers ported and **binary-verified** directly against official **Sony ILME-FX6 Firmware Ver. 6.02** (`BODYDATA.DAT` SHA-256 `dbb814d5a5996cb8...`).

> **100% RAM-Only by Design**: Zero internal flash (`/usr`, `/setting`, `/dev/nflasha*`) is ever written. A 10-second battery pull restores the FX6 to 100% factory stock — safe on both owned and work/rental FX6 bodies.

| Module | Directory | Mode | What it does |
|---|---|---|---|
| **Internal 4.2K CinemaDNG RAW (v3.4)** | `internal-raw/` | 100% RAM-only | Uncompressed 16-bit Linear 4.2K (`4288×2408`, 23.976 fps, zero-drop) directly to Slot-2 CFexpress Type A (`exFAT`/`FAT32` multi-clip `FX3POOL3`), dual-slot Red-REC auto-sync (`libmpr` stride `0x1C40`, `slot_id +0x2C0`) + Delete trigger, 128B-aligned `CP_HDMI_DBG_BASE`, plus DaVinci Resolve DNG + 24-bit WAV unpacker |
| **Open Gate + 3:2 Playback + LCD Fix + 4.2K MXF** | `open-gate-ram/` | 100% RAM-only | Read-only FX6 check + RAM-only Open Gate launcher (`fx6_apply.py`), plus all 6 Unicorn-verified FX6 6.02 design suites: `avdec32_fx6_v1` (in-camera 3:2 playback), `lcd32_fx6_v2` (32px-aligned 3-band/jitter fix) + 6 `HAITA`-free anamorphic de-squeeze/AF presets, `ogsq_fx6_v2` (23.98p/25p/29.97p), `sq60_og_fx6_v1` (S&Q 60→24p `1920×1280`), native 4.2K (`4224×2816` & `4224×2784`) XAVC-I MXF, and experimental `col11` 3.8K 60p crop unlock |
| **USB-C 3.0 SSD Recording** | `usb-ssd-standalone/` | 100% RAM-only | Standalone USB-C 3.0 SSD recorder & probe (`libInfraMediaConfig` + `libInfraMediaCommon` 5-instruction byte-verified RAM patch) |
| **Native DOOM on FX6** | `doom/` | 100% RAM-only | Native ARM64 DOOM using FX6's split `libInfraInput.so` + `libgrm.so` + hardware speaker audio (`OSAL 0x92840747`) *(bring your own `DOOM1.WAD` — not included)* |
| **Exposure & WB Overlays** | `exposure-wb-overlays/` | LUTs + OSD tools | False-color / exposure / white-balance monitoring LUTs and OSD scope tools |
| **Fuji Film Simulation LUTs** | `fuji-luts/` | `.cube` LUTs | S-Log3 → Classic Chrome / Eterna / Provia / Velvia / Acros `.cube` generator and LUT pack |

## Verified ILME-FX6 Ver. 6.02 Offset Map

- `libInfraInput.so` `InfraInput::GetInstance()`: `0x00026528` *(FX6 splits FX3's `libObj.so`)*
- `libgrm.so` `FBResourceManager::instance`: `0x00050778`
- `libInfraIndctr.so` UIPC LED queue: `0x807e002f` (11× verified) · `appFw.so` `OSAL_SYSTEM_SOUND`: `0x92840747` (60× verified)
- `libmpr.so` `s_recSequenceInfo`: `0x01bafd00` (`mng[4]` base `+0x08`, **stride `0x1C40`**, **`slot_id` `+0x2C0`**)
- `libInfraMediaConfig.so` `mp_infraIns`: `0x0001c478`
- `libInfraMediaCommon.so` `devinfo`: `0x00073530` / `0x0007351c` · `rootdev`: `0x00073548` / `0x00073528` · `mcmn_drv_scsi_open`: `0x0003eb2c` (`mount` `0x0003ee64`, `reject` `0x0003eee0`) · `"/dev/sda"`: `0x0004ec5f`
- `cpapp-b.bin` `CP_HDMI_DBG_BASE`: `0x016f08bc` *(128B-aligned DMA `0x016f0880`)* · `CP_SSRW_DESC`: `0x013af9d0` · `CP_SYNCRAW_META`: `0x0163b29c` · `CP_OUTSZ_4K`: `0x01626bac` · `CP_REC_08C0_L`: `0x00d5f5a6`
- `av-cam.bin` `avdec32` sentinel: `0x00b9514c` · threshold sites: `0x1d1388`, `0x21bed0`, `0x21bf94`, `0x21c31c`, `0x21f800`


## Verified ILME-FX6 Physical Button Map (`appFw.so` @ `0x224e9f8`)

Core Multi-Selector (`UP 0x0003`, `DOWN 0x0030`, `LEFT 0x0015`, `RIGHT 0x01AF`, `ENTER 0x01AC`), `MENU` (`0x01AB`), and Body `REC` (`0x01F0`) match FX3. Cinema Line body controls differ and are mapped natively:

- **Internal RAW (`internal-raw/`)**: Auto-syncs to **any REC button** (Body `REC`, Top Handle `REC`, or Smart Grip `REC` via `libmpr.so`), plus manual toggle on **`CANCEL/BACK` (`0x719A`)** or **`CLIP FLAG` (`0x71C1`)** *(FX6 has no Trash/Delete button)*.
- **Native DOOM (`doom/`)**:
  - **Move / Turn**: Multi-Selector (`UP`/`DOWN`/`LEFT`/`RIGHT`)
  - **Fire**: Body `REC` (`0x01F0`) or Handle/Grip `REC` (`0x7062`)
  - **OK / Use / Open Doors**: Multi-Selector Push (`0x01AC`), SEL/SET Dial Push (`0x7023`), `ASSIGN 4` (`0x7048`), or `PUSH AUTO FOCUS` (`0x7060`)
  - **Strafe L / R**: `ASSIGN 1` (`0x7045`) / `ASSIGN 2` (`0x7046`) or Zoom Rocker (`0x7151`/`0x7150`)
  - **Next Weapon**: `ASSIGN 3` (`0x7047`) · **Run**: `ASSIGN 5`/`6` (`0x7049`/`0x704A`)
  - **Automap**: `DISPLAY` (`0x71A1`) · **Confirm Yes**: `THUMBNAIL` (`0x71A3`) · **Menu/Esc**: `MENU` (`0x01AB`)
  - **Clean Exit**: Hold **`CANCEL/BACK` (`0x719A`)** (1.5 s) or press **`MENU` + `CANCEL/BACK`**

## Quick Start (macOS)

1. Double-click **`SETUP_MAC.command`** in the repository root (creates `.venv`, installs `pyusb`/`libusb-package`/`pycryptodomex`, and runs all offline self-tests).
2. Connect your **ILME-FX6 (Ver. 6.02)** in **USB Mass Storage** mode and start with the read-only check (`open-gate-ram/check_fx6_readonly.command`) or any RAM-only `.command` launcher.

## Rebuilding From Source (Optional)

```bash
.venv/bin/pip install ziglang
.venv/bin/python internal-raw/build_raw_rec.py
.venv/bin/python usb-ssd-standalone/build_usb_ssd_mount.py
.venv/bin/python doom/build_fx3_doom.py
```

## Credits

- USB transport & FX6 Open Gate foundation: [ArcaneLantern/fx6-open-gate-test](https://github.com/ArcaneLantern/fx6-open-gate-test)
- Sony PMCA protocol layer: [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE)
- DOOM engine: [ozkl/doomgeneric](https://github.com/ozkl/doomgeneric) (GPL-2.0)
