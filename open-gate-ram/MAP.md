# Sony ILME-FX6 (Ver. 6.02) — Offline Firmware Architecture Map

> **Scope:** Read-only offline architectural map derived from Sony ILME-FX6 Ver. `6.02` `BODYDATA.DAT` (SHA-256 `dbb814d5a5996cb8cbf75ef305e89f55cad6af9979c3c8911e2c5b5391bec339`) and cross-referenced against FX3 Ver. `7.02` and `ArcaneLantern/fx6-open-gate-test`.  
> **Borrowed-camera safety boundary:** On any borrowed FX6, stay **strictly RAM-only** (volatile USB service-mode checks/tests cleared by a 10s battery pull). Never write to `/usr` or `/setting` on gear you do not own.

---

## 1. Package Identity (`unpacked/config.yaml`)

| Field | Sony ILME-FX6 (Ver. 6.02) | Sony ILME-FX3 (Ver. 7.02) |
| :--- | :--- | :--- |
| **Model ID** | `0x91040086` | `0x9104008A` (FX3) |
| **Firmware Version** | `6.02` | `7.02` |
| **SoC / Crypter** | `CXD90057_k0` (BIONZ XR) | `CXD90057_k0` (BIONZ XR) |
| **Sensor** | IMX510 (`4240×2832` full-frame) | IMX510 (`4240×2832` full-frame) |
| **Normal USB VID:PIDs** | `054c:0448`, `054c:047d`, `054c:0d21` | `054c:...` |
| **Updater USB VID:PID** | `054c:03e2` | `054c:03e2` |
| **IBIS Hardware** | **None** (zero SteadyShot `CamCoreL0` crash risk!) | 5-axis IBIS (requires `SteadyShot = Off`) |
| **Still / Photo Mode** | **None** (boots straight into Video) | Still + Movie mode switch |

---

## 2. eMMC Partition Layout (`0300_partconf/partinf.conf`)

| Partition | Size | Role | Notes vs. FX3 7.02 |
| :--- | ---: | :--- | :--- |
| `/dev/nflasha1` | 23.9 MB | SYSTEM (Updater) | Same |
| `/dev/nflasha2` | 20 MB | SYSTEM (`/setting`, vfat RW) | Same |
| `/dev/nflasha3` | 75 MB | SYSTEM (Main: `vmlinux.bin`, `av-cam.bin`, `initrd.img`) | Same |
| `/dev/nflasha4` | 12 MB | MPR Flash Backup | Same |
| `/dev/nflasha5` | 300 MB (194 MB image) | Warm Boot Image (hibernation snapshot) | Same `nflasha5` mechanism as FX3 |
| `/dev/nflasha6` | 25 MB | Jiritsu | Same |
| `/dev/nflasha7` | 16 MB | Rootfs | Same |
| `/dev/nflasha8` | 64 MB (22 MB image) | CP Data (`cpapp-b.bin`, `DmmCfg.bin`) | Same |
| `/dev/nflasha10` | 12 MB | Work (`/tmp` VFAT flash) | Same (use RAM tmpfs `/tmp_wbshd`, not `/tmp`) |
| `/dev/nflasha11` | 500 MB | Log | Larger log partition |
| `/dev/nflasha15` | 500 MB (425 MB image) | `/usr` (ext2 RO) | Same |
| `/dev/nflasha18` | 20 MB | LensData | Same |
| `/dev/nflasha20` | 100 MB | LutData | Larger LUT store |
| `/dev/nflasha23` | 64 MB | `PMBP` (Customer Group) | FX6-specific extra partition |

---

## 3. Core Binaries & Shared Libraries (`0700_part_image/dev`)

| Path | Size | SHA-256 (first 16) | FX3 7.02 Parity |
| :--- | ---: | :--- | :--- |
| `nflasha3/av-cam.bin` | 12,939,512 B | `56684d830eab1e30` | Same `imola_dec_state` + `vdt_flow_pcie_read_image` architecture |
| `nflasha3/vmlinux.bin` | 6,610,952 B | `f8179a5497547e72` | Same AArch64 Sony CE Linux |
| `nflasha8/cpapp-b.bin` | 17,952,816 B | `b432af7212a4f938` | Same ARM/Thumb coprocessor base (`0x108000`, entry `0x10800c`) |
| `nflasha8/DmmCfg.bin` | 41,552 B | `1e71bb9dcf7bcafe` | Same key IDs (`0x3f1`, `0x369`, `0x498`, `0x488`, `0x489`) |
| `nflasha15/bin/im.elf` | 40,920 B | `87d672bd6abbcf69` | Same camera host executable |
| `nflasha15/bin/startBTCore.sh` | **503 B** | **`e3fabc3c31bafb47`** | **BYTE-FOR-BYTE IDENTICAL to FX3 7.02** |
| `nflasha15/bin/fserr.sh` | 707 B | `f34eabc41d2603f8` | **BYTE-FOR-BYTE IDENTICAL to FX3 7.02** |
| `nflasha15/bin/get_finger_print.sh` | 168 B | `845f5d3c5d6827e9` | **BYTE-FOR-BYTE IDENTICAL to FX3 7.02** |
| `nflasha15/lib/libIMDB.so` | 79,728 B | `a088ef303793497a` | Same library loader pattern |
| `nflasha15/lib/libmpr.so` | **28,930,040 B** | `f3c0e3c8c12415b7` | ~10× FX3 size — handles Cinema Line **MXF** (`XAVC-I` / `XAVC-L`) + MP4 |
| `nflasha15/lib/appFw.so` | 50,520,424 B | `626431e071302ff7` | Cinema Line UI (no Photo mode; includes native 1.3×/2.0× De-Squeeze & S&Q) |
| `nflasha15/lib/libosal_uipc.so` | 43,752 B | `fe248d226863722b` | Same UIPC IPC layer |
| `nflasha15/lib/libInfraInput.so` | 93,448 B | `c2f04d9607bfb06e` | Replaces FX3's monolithic `libObj.so` for button input (`InfraInputBase`) |
| `nflasha15/lib/libInfraIndctr.so` | 72,696 B | `57f621d4283b335e` | Replaces `libObj.so` for Tally LEDs (`CIFInfraIndctr::GetInstance`, `snd_msg`) |
| `nflasha15/lib/libgrm.so` | 265,376 B | `0f9f922664ad2381` | Replaces `libObj.so` for OSD framebuffer (`MessageOSDUpdateNoSwap`, `UIResponse::executeSwap`) |

**Kernel Modules Present (`/usr/kmod/`):** `xhci-hcd.ko`, `xhci-plat-hcd.ko`, `xhci-pci.ko`, `usb-storage.ko`, `cdc-acm.ko`, `cdc_ether.ko`, `cdc_ncm.ko`, `nvme.ko`, `nvme-core.ko`, `dmm.ko`, `indctr.ko`, `pcie-if.ko`, `pcieatu.ko`.

---

## 4. Coprocessor (`cpapp-b.bin`) & DMM (`DmmCfg.bin`) Findings

### 4.1 IMX510 Sensor Modes Present in FX6 `cpapp-b.bin`
- Load base matches FX3 (`0x00108000`; reset vector jumps to `0x0010800c`).
- All three key FX3 Open Gate sensor-mode IDs exist in FX6 `cpapp-b.bin`:
  - **`0xe011` (`col 1`, full-height `4240×2832`, 12-bit, 36.75 fps ceiling):** present at file offsets `0xcf86d8`, `0xcf8718`, `0xcf8a90`, `0xcfda2c`. (Note: FX6 never invokes full-height readout stock because it has no Photo mode — which is why running `0xe011` triggered `E95-311` until `fx6-open-gate-test` PR #3 added `fx6_fix_e95_dist_v1`.)
  - **`0x08c0` (23.98p) & `0x0820` (25p / 29.97p):** present around `0xc9e568`, `0xcf8a2c`, `0xcfd964`, `0xd54b64`. Currently `fx6-open-gate-test` only patches `0x8c0` (23.98p); `0x820` is open for 25p/29.97p.
  - **`0x5020` (`col 2`, 2×2 binned full-sensor 3:2 `2120×1416`, 12-bit, ~89 fps ceiling):** present at `0xc9e520`, `0xc9e694`, `0xcf8a10`, `0xcfd92c` with `2120×1416` geometry tables at `0xc6257c..0xc62674` — confirming the exact same **S&Q 60→24p Full-Frame 3:2 (`1920×1280`)** path exists on FX6 silicon!

### 4.2 `DmmCfg.bin` Memory Arena Layout
| Key | `DmmCfg.bin` Offset(s) | Stock Config | Implication for FX6 Open Gate |
| :--- | :--- | :--- | :--- |
| **`0x3f1`** | `0x3ab4`, `0x3bb8..0x3c34` | `8 × 13.27 MB` (`0x00ca8000`, `3840×2304` ceiling) | FX6 requires re-carving `0x3f1` (`8 → 7` slots) even for 3.8K (`14.75 MB` = `0x00e10000`). Same `106.95 MB` parent arena also fits **`7 × 15.27 MB` (`0x00e90000`)** for native **4.2K (`4224×2816`)** (just like FX3!). |
| **`0x369`** | `0x986c` (`uid 0x4ab`) | 4K Decode YC pool | Target pool for in-camera 3:2 playback (`avdec32`). |
| **`0x498`** | `0x9e1c` (`uid 0x5f2`) | 8K Decode YC pool (tiny unit count) | Starves 3:2 playback if pixel threshold stays at `4096×2160` (`8.85M px`). |
| **`0x488` / `0x489`** | `0x18b8`/`0x9804`, `0x641c`/`0x9814` | 4K / 8K PCIe Read Image pools | Same 2-unit 8K starvation trap as FX3 (`vdt_flow_pcie_read_image`). |

---

## 5. `av-cam.bin` Recording & 3:2 Playback Architecture

### 5.1 Recording Rasters Present in `av-cam.bin` Data Region
- `3840×2160` (QFHD): `224` occurrences (XAVC-I, XAVC-L 4:2:2 10-bit, XAVC-L 4:2:0 8-bit)
- `4096×2160` (DCI 4K): `83` occurrences (kept separate from QFHD in MXF headers!)
- `1920×1080` (HD / S&Q): `439` occurrences
- `7680×4320` (8K shared codebase): `64` occurrences (no `5760×3240` profiles in FX6 `av-cam.bin`)

### 5.2 In-Camera 3:2 Playback (`avdec32` Direct Structural Match!)
All **five** exact ARM64 4K-vs-8K pixel-threshold `ADD` instructions (`imm12 = 0x654`, same exact opcodes `0x11595149`, `0x115952e9`, `0x1159514a`, `0x11595309` as FX3 7.02's `avdec32_fx3_v1`!) appear cleanly in FX6 6.02 `av-cam.bin`:
- `0x1d1388` (`0x11595149`)
- `0x21bed0` (`0x115952e9`)
- `0x21bf94` (`0x115952e9`)
- `0x21c31c` (`0x1159514a`)
- `0x21f800` (`0x11595309`)

Alongside matching `MOVZ` pool selectors (`0x47c..0x47f`, `0x369`, `0x488`, `0x489`, `0x498`) and the exact same `imola_dec_state` / `vdt_flow_pcie_read_image` pipeline — making **in-camera 3:2 playback on FX6 6.02** the cleanest, highest-confidence first port from FX3.

---

## 6. Display, SDI & Anamorphic De-Squeeze (`appFw.so` + `cpapp-b.bin`)

- **Why FX6's current community LCD step breaks:** FX6 has a different LCD panel/OSD routing plus 12G-SDI (`[DISP]:sdi_size_sub`, `SequenceAsync_SetSdiRemoteIf.cpp`) and `model::get_yuv_layout_for_shooting(...)` in `appFw.so`.
- **Native FX6 De-Squeeze advantage:** Unlike early FX3 builds, FX6 6.02 already ships native `1.3×` and `2.0×` LCD + HDMI De-Squeeze (`EXTERN_VAL_DE_SQUEEZE_DISP_1_3X`, `EXTERN_VAL_DE_SQUEEZE_DISP_2_0X`, `PID_SET_ANAMO_DESQUEEZE_SCALE`, `SendVDF_DeSqueeze`), gated by `HAITA_DE_SQUEEZE_DISP_ON_MOVIE_MODE` in `appFw.so`.
- Keeping FX6 menu De-Squeeze **OFF** and targeting `cpapp-b.bin`'s `SendVDF_DeSqueeze` / aspect scaler & AF frame rects (mirroring FX3's `0x1df7b8` + 9 AF rects) is the clean path to both fixing the 3:2 LCD preview and unlocking full AF with De-Squeeze.

---

## 7. Prioritized Roadmap (Offline First → Borrowed FX6 RAM-Only)

| Priority | Target Feature | Confidence | Key Architectural Note |
| :---: | :--- | :--- | :--- |
| **1** | **In-Camera 3:2 Playback (`avdec32_fx6_v1`)** | Very High | All 5 exact `0x11595xxx` threshold opcodes + `0x369`/`0x488` DMM pools already located in `av-cam.bin`. |
| **2** | **25p & 29.97p (`0x820`)** | High | Same IMX510 `col 1` (`0xe011`) + `0x820` table structure as FX3 `ogsq_fx3_v2`. |
| **3** | **Fix 3:2 LCD Preview + De-Squeeze + AF** | High | Trace `SendVDF_DeSqueeze` & LCD output rects in `cpapp-b.bin` (bypassing `HAITA_DE_SQUEEZE_DISP_ON_MOVIE_MODE`). |
| **4** | **S&Q 60→24p Full-Frame 3:2 (`1920×1280`)** | High | IMX510 `col 2` (`0x5020`, `2120×1416` 12-bit) confirmed present in FX6 `cpapp-b.bin`. |
| **5** | **Native 4.2K (`4224×2816`) XAVC-I MXF** | Medium-High | DMM `0x3f1` arena fits `7 × 15.27 MB`; requires updating FX6's 28.9 MB `libmpr.so` MXF writer + `av-cam.bin` XAVC-I profiles. |
| **6** | **Permanent Boot Daemon *(OWNED FX6 ONLY)*** | Medium | `startBTCore.sh` (503 B) & `nflasha5` match FX3 byte-for-byte, `libInfraInput.so`/`libInfraIndctr.so`/`libgrm.so` are cleanly separated, **but** FX6 has no Photo mode — requires verifying safe early-boot / standby timing before Movie allocates DMM pools. **Never flash a borrowed camera.** |

---

## 8. Cross-Check vs. `ArcaneLantern/fx6-open-gate-test` & Verified `avdec32_fx6` Sites

### 8.1 Upstream `fx6-open-gate-test` Gaps Confirmed Against FX6 6.02 Binaries
- **XAVC-I QFHD (10-bit 4:2:2 MXF) has massive encoder headroom:** At `3840×2560`, XAVC-I uses only `44.3 MB` of its `100.8 MB` CD block (`0x486`) and `3.7 MB` of its `9.5 MB` multi block — leaving plenty of room for native **4.2K (`4224×2816`) XAVC-I MXF** (`~53.6 MB` CD << `100.8 MB`, `7 × 15.27 MB` inside DMM `0x3f1`).
- **Why XAVC-L 4:2:2 10-bit was left out:** Stock `3840×2160` already uses `33.2 MB` of its `33.85 MB` LD block (`0x473`); `2560` rows needs `39.35 MB` LD + `11.14 MB` multi (requires enlarging LD/multi blocks in `DmmCfg`).
- **Why upstream `lcd32_fx6_v1` (`S16`) broke on two FX6s (jitter / 3 horizontal bands):** FX6 uses a `1280×720` 16:9 panel (type 1, code 2). Upstream remapped panel code `2 → 5 (17:9)` to force pillarboxing to `(100, 0, 1080, 720)`. Two prime suspects identified in `FX6_PORT_SCREEN.md`: (a) `x=100` / `w=1080` are **not 16/32-px aligned** (`100 % 16 = 4`, `1080 % 16 = 8`), and (b) second layout routine `0x60af6e` may alternate with `0x1db458` causing rapid horizontal jitter.
- **No in-camera 3:2 playback yet:** Upstream `FX6_PORT.md` explicitly notes FX6 3:2 clips do not play back in-camera yet.

### 8.2 Verified FX6 6.02 `avdec32` Playback Sites (`av-cam.bin`)
Direct instruction-level comparison against hardware-proven FX3 7.02 `avdec32_fx3_v1`:

| Role | FX3 7.02 Offset | FX6 6.02 Offset | Stock ARM64 Word | Context Match |
| :--- | :--- | :--- | :--- | :--- |
| Threshold `ADD #0x654<<12` #1 | `0x1c6628` | **`0x1d1388`** | `0x11595149` | **7/7 surrounding words identical** |
| Threshold `ADD #0x654<<12` #2 | `0x2381a0` | **`0x21bed0`** | `0x115952e9` | **7/7 surrounding words identical** |
| Threshold `ADD #0x654<<12` #3 | `0x238264` | **`0x21bf94`** | `0x115952e9` | **7/7 surrounding words identical** |
| Threshold `ADD #0x654<<12` #4 | `0x2385ec` | **`0x21c31c`** | `0x1159514a` | **7/7 surrounding words identical** |
| Threshold `ADD #0x654<<12` #5 | `0x23bad0` | **`0x21f800`** | `0x11595309` | **7/7 surrounding words identical** |
| 10-bit EBC 5/4 factor | `0x21a2c8` | **`0x1fdd88`** | `0x321f0be8` | Exact 5-word match (`1400002e 321f0be8 3900a6c8 b94032e8 340001c8`) |
| Decoder bypass branch | `0x23d878` | **`0x2211e4`** | `0xaa1703e0` | Exact surrounding guards (`b9404808 7100051f 54000341 ... 7940b808 7140091f`) |
| 4K/8K pool remap (`0x47c..0x47f`) | `0x218ab4..0x218b3c` | **`0x1fc33c..0x1fc3e4`** | `movz w21/w20, #0x47c..0x47f` | Same function (`0x1fdd88 - 0x1fc33c = 0x1a4c`), ready for full disassembly & Unicorn proof |

