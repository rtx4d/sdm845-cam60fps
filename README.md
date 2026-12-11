# sdm845-cam60

Tools and notes for adding a sharp (non-binned) 1080p60 video mode to the rear
camera of Snapdragon 845 phones running a CamX camera stack, as extract-utils
blob fixups.

Most SDM845 sensor modules ship 60 fps only as a 2x2 binned 1080p mode, often
flagged as high speed, so 1080p60 is either missing or soft. The fix is to turn
one of the existing modes into a non-binned crop of about 3840x2160 that runs
at 60 fps, and to make the CHI override pick it for 1080p video. ISP scaling
from full resolution pixels to 1080p gives a much sharper picture than binning.

This is not a one-click tool. Parsing the blobs, finding the selection logic
and generating the fixups is automated; the sensor timing has to be found on
the phone, since the limits (shortest line length, PLL ceiling, CSI and IFE
rates) are not in the blobs.

## What gets patched

| Blob | Why |
| --- | --- |
| `vendor/lib*/camera/com.qti.sensormodule.*.bin` | the new mode: sensor registers, timing record, stream configuration, capability, PDAF pattern |
| `vendor/lib*/hw/com.qti.chi.override.so` | sensor mode selection: accept modes faster than requested, aspect ratio / size tolerances |
| `vendor/etc/camera/camxoverridesettings.txt` | `maxNonHfrFps=60`, so 60 fps AE ranges are advertised without HFR |
| `media_profiles_vendor.xml` | 1080p bitrate (40 Mbps at 60 fps), applies after a reboot |
| `vendor/lib*/hw/camera.qcom.so` (some) | IPE clock budget for 60 fps when the app sends no session parameters |
| `com.qti.tuned.*.bin` (some) | tuning nodes that follow the mode index, when modes are swapped |

## Tools

All tools are plain Python 3, no dependencies. `chiscan.py` heuristics need
`llvm-objdump` (part of the AOSP prebuilts), `aptest.py` needs `adb` and
`ffmpeg`.

### ppdump.py: what modes does the sensor have

```
$ ./ppdump.py com.qti.sensormodule.nubia_imx499.bin
mode  image      pd        str  fps     line  frame  pclk(M)  bin  cap     sensor (SMIA)
   0  4656x3496  560x832     2  29.15    5120   3550    600.0  1x1  normal  out 4656x3496 bin 1x1 x 0-4655 y 0-3495 dig@0,0 vt 1590MHz op 1500MHz csi 6000Mbps k=4.00
   3  4096x2160  560x536     2  30       5120   2238    412.8  1x1  normal  out 4096x2160 bin 1x1 x 0-4655 y 668-2827 dig@282,0 vt 1032MHz csi 4128Mbps k=4.00
   6  1920x1080  560x540     2  30       5120   1302    120.0  2x2  normal  ...
   7  1920x1080  560x540     2  60       5120   1136    209.6  2x2  HFR     ...
```

- `image` / `pd`: stream configuration (image and PDAF virtual channel),
  `str`: streams actually used by the mode
- `fps line frame pclk bin`: the resolutionData record CamX uses for timing.
  `pclk` is outputPixelClock, the IFE clock is derived from it
- `cap`: capability, `HFR` modes are only used for high speed sessions
- `sensor`: decoded Sony / SMIA registers: output size, binning, analog crop,
  digital crop offset, VT and OP PLL VCO, CSI link rate
- `k`: line length units per VT clock (VT VCO / (0x0301 * 0x0303)). It is fixed
  for a sensor (4 on the IMX363 / IMX380 / IMX499, 8 on the IMX519), so it
  predicts the VT VCO a new line length / frame length needs at 60 fps

`--regs A,B` diffs the registers of two modes, `--pd` prints the per mode PDAF
entries, `--nodes` the whole descriptor table.

### mkmode.py: build a mode from a recipe

A recipe (`recipes/*.py`) describes the edit as a list of ops (see
`cam60/recipe.py`), the common case is one call:

```python
from cam60.recipe import crop_mode

BLOBS = ['vendor/lib/camera/com.qti.sensormodule.nubia_imx499.bin']
FUNCTION = 'blob_fixup_imx499_1080p60'
COMMENT = """..."""

def ops(m):
    return crop_mode(6, rows_from=3, pll_from=0, width=3840, height=2160, sensor_width=4656,
                     line_length=5120, frame_length=2220, pixel_clock=780000000,
                     analog_crop=False, pll={0x0306: 341}, pd_from=3,
                     expect={'width': 1920, 'height': 1080, 'fps': 30.0})
```

```
./mkmode.py recipes/foo.py stock.bin -o test.bin     # push test.bin to the phone
./mkmode.py recipes/foo.py stock.bin --emit          # code for extract-files.py
```

`--emit` prints a self-contained blob fixup function (the parser from
`cam60/runtime.py` plus the resolved op list) and the `blob_fixups` entry, so
the device tree doesn't depend on this repo.

### chiscan.py: find the selection patches

```
./chiscan.py com.qti.chi.override.so [--dump DIR]
```

- tells which sensor mode selection the CHI override has: `FindBestSensorMode`
  with inlined conditions (Nubia, Oppo) or separate `IsMatching*` functions
  (Meizu, ZTE), or a stripped build
- checks the known patches of all devices in `recipes/` (`cam60/known_patches.py`):
  a unique match means the same build, the patch carries over
- heuristics for the inlined variant: the frame rate check
  `|modeFps - fps| < 0.5` becomes `-(modeFps - fps) < 0.5` (`vabs` -> `vneg`,
  `fabs` -> `fneg`) and the initial best aspect ratio difference 10.0 becomes
  0.21875. It prints ready `sig_replace` lines; verify them in the
  disassembly, there can be more than one 10.0 candidate
- `--dump DIR` writes the disassembly around every use of the selection log
  strings, the starting point for patching by hand

### aptest.py: test on the phone

```
./aptest.py SERIAL video q=1080p fps=60 rec=10:p60 q=2160p fps=30 rec=6:uhd30 photo shot:photo
```

Drives Aperture (LineageOS camera) over adb, pulls the recordings and prints
the real frame rate, frame interval histogram, bitrate and the number of
duplicated consecutive frames (a 30 fps sensor behind a 60 fps stream).

## Workflow for a new phone

1. Extract the stock blobs. Find the rear sensor module: the camera with the
   largest `android.sensor.info.pixelArraySize` in `dumpsys media.camera`,
   then the module whose mode 0 has that size (the sensor name in the file
   name is not always the main camera; on the Nubia Z18 the IMX519 module is
   unused and the main camera is the IMX499).
2. `ppdump.py` the module. Note the non-binned 16:9 mode (rows and PDAF
   source), the full size mode (fastest PLL and CSI rate), `k`, and which modes
   are `normal` and unused by the stock camera app.
3. Enable the CHI logs (`overrideLogLevels=31` in camxoverridesettings.txt,
   `adb logcat -G 64M`), record 1080p60 in Aperture and read the selection:
   `Desired sensor mode` / `frameRate`, `Select sensor mode condition`,
   `aspectRatioDiff`, `SelectedMode`. This shows what the new mode has to win
   against.
4. Design the mode. Usually: rows of the non-binned 16:9 mode, PLL and CSI
   rate of the full size mode, 3840x2160 output, frame length = height +
   vertical blanking, line length as short as the sensor allows. VT VCO needed
   = line_length * frame_length * 60 * (0x0301 * 0x0303) / k.
5. Write a recipe, `mkmode.py -o`, push the module (`adb remount` or remount
   /vendor rw), restart the camera provider with the camera closed, test with
   `aptest.py`, look at a frame.
6. `chiscan.py` the CHI override, apply the patches, repeat 5 until the new
   mode is selected for 1080p30 and 1080p60, and 4K, photo and the front
   camera still work.
7. `mkmode.py --emit` into extract-files.py, add the chi `sig_replace` lines,
   `maxNonHfrFps=60`, the bitrate. Check that extract-files.py reproduces the
   tested blobs byte for byte (`tests/check_recipes.py` does the same for this
   repo).

## Things learned the hard way

**Sensor mode selection (CHI override)**

- CameraX pairs 1080p video with a 1600x1200 preview, so the requested aspect
  ratio is not 16:9. An exact aspect ratio match falls back to the 4:3 full
  size mode at 30 fps; allow 0.22 of difference.
- Modes have to be at least as fast as requested, not exactly as fast.
- Some CHI builds ignore the frame rate the app asks for and always want 30 fps
  (Nubia Z18). Then the new mode has to win on resolution: make it the
  smallest normal mode that passes the width / height checks (width at least
  about 1.11x the stream width), e.g. 3840x2160 against a 4096x2160 30 fps mode.
- `HFR` capability modes are skipped for normal sessions. Set capability 0 on
  the new mode, or 1 on binned modes that would otherwise win.

**Sensor timing**

- Whether a horizontal crop shortens the line depends on the sensor. The
  IMX519 runs a 3840 wide crop with a 25% shorter line; the IMX499 needs the
  full width line length (5120) even with a crop, anything shorter gives
  stripes or a white / black picture with no error at all. Bisect the line
  length on a safe (slow) PLL first, look at frames, not only at the frame rate.
- When the line can't shrink, the VT PLL has to go up. Stock modes show how far
  the sensor is driven elsewhere (or on other phones with the same sensor).
  Nubia Z18: IMX499 VT VCO 1590 -> 2046 MHz, the IMX519 of the Nubia X runs
  1986 MHz stock.
- On Sony sensors in single PLL mode (0x0310 = 0) the CSI rate is tied to the
  VT clock; the dual PLL mode of the full size mode gives an independent output
  PLL.

**ISP**

- The IFE clock follows the outputPixelClock of the timing record, not the
  real CSI rate. A fast link with a low IFE clock fails with
  `cam_vfe_irq_err_top_half ... Status1=0x1e00` and a bus error, then
  `SOF freeze`. Raise outputPixelClock until `vfeClk` (CamX ISP info log)
  covers the link (Nubia Z18: 780 MHz for 6000 Mbps -> 610 MHz IFE).
- `Status1=0x80` is a CAMIF violation: the sensor sent a different frame than
  configured (line too short, wrong crop).
- Full sensor width at 60 fps can need both IFEs: `enableDualIFE=TRUE`
  (Smartisan).
- Without session parameters the IPE clock is budgeted for 30 fps, patch
  `IPENode::UpdateClock` in camera.qcom.so (Oppo, ZTE).

**PDAF**

- Simplest: drop the PDAF stream (`streams` 1 in the record). PD processing may
  not keep up at 60 fps on some phones, and AF falls back to contrast, which
  hunts on flat scenes.
- To keep PDAF, read the same rows as the mode the PD pattern comes from (crop
  digitally, not in the analog window) and copy its PD stream and pattern.
  Copy pattern values in place: the per mode entries refer to pattern nodes by
  id, and moving references makes CamX drop the whole module (the camera
  disappears from `dumpsys media.camera`).

**Testing**

- Don't kill the camera provider while the camera is open: CPAS stays started
  (`cam_cpas_hw_start: Client 0 is in start state`), the CSIPHY is no longer
  reconfigured and later tests lie. Close the app first, reboot if it
  happened.
- /vendor is read-only again after a reboot: remount before pushing, and check
  the md5 on the phone. Overlayfs uppers can shadow pushed files.
- Aperture reopens the last used camera; check which device is open.
- media_profiles changes need a reboot.
- CamX logs: `logInfoMask=0xFFFFFFFF` and `systemLogEnable=TRUE` in
  camxoverridesettings.txt, with a big logcat buffer.

## Devices

| Recipe | Phone | Sensor | New mode | Extra patches |
| --- | --- | --- | --- | --- |
| `meizu_sdm845-common` | Meizu 16th / 16th Plus | IMX380 | mode 3: 3840x2160@60 crop of the full readout, VT PLL +25%, 5609 Mbps, no PDAF; HFR 720p moved to mode 2 | tuned bin node swap, chi |
| `nubia_nx606j` | Nubia Z18 | IMX499 | mode 6: 3840x2160@60 digital crop, VT VCO 2046 MHz, 6000 Mbps, IFE clock raised, PDAF of mode 3 | chi |
| `nubia_nx616j` | Nubia X | IMX519 | modes 4, 5: 3840x2160@60 analog crop, PLL of mode 0, no PDAF | chi |
| `nubia_nx619j` | Nubia Red Magic Mars | IMX519 | same as nx616j | chi |
| `oppo_findx` | Oppo Find X | IMX519 | mode 5 (4656x2618) at 60 fps with the PLL of the 50 fps mode 0 | chi, camera.qcom.so |
| `smartisan_trident` | Smartisan R1 | IMX363 | mode 1: 4032x2272@60 (Xiaomi register list), no PDAF, binned modes HFR | chi, dual IFE |
| `zte_akershus` | ZTE Axon 9 Pro | IMX363 | mode 1: 4032x2272@60 (same list) | chi, camera.qcom.so |

LG caymanslm / style3lm (Samsung S5KGM2) were tried and left out: the sensor
modules only have 60 fps as 4x4 binned modes and the result was too soft.

## Tests

```
tests/check_recipes.py FIXTURES
```

Applies every recipe to the stock module and compares with the committed one,
both through `mkmode` and through the emitted extract-files.py code.
`FIXTURES/<recipe>/{stock,patched}/<blob path>` comes from the vendor commits,
see the script. Blobs are not part of this repo.
