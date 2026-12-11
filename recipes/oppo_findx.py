"""Oppo Find X (findx), IMX519: 'findx: Add 1080p60 video recording mode'.

Also needs the chi and camera.qcom.so patches, see chiscan.py.
"""
BLOBS = ['vendor/lib64/camera/com.qti.sensormodule.sunny_imx519.bin']
FUNCTION = 'blob_fixup_imx519_1080p60'
COMMENT = """
Mode 5 (4656x2618, 16:9 crop with the type 2 PDAF the AF tuning expects)
at 60 fps: PLL, CSI rate and readout timing of mode 0 (4656x3496@50)
"""


def ops(m):
    line_length, frame_length = m.modes[0].get('line_length'), m.modes[0].get('frame_length')
    fll = int(line_length * frame_length * 50.0 / (line_length * 60.0))
    return [
        ('expect', 5, {'fps': 33.0}),
        ('regs_from', 5, 0, [0x0303, 0x0307, 0x030B, 0x030D, 0x030E, 0x030F, 0x0820, 0x0821, 0x0822,
                             0x0823, 0x3C07, 0x3F78, 0x3F79]),
        ('regs16', 5, {0x0340: fll}),
        ('record', 5, {'frame_length': fll, 'pixel_clock': m.modes[0].get('pixel_clock'), 'fps': 60.0}),
    ]
