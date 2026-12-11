"""Nubia X (nx616j), IMX519: 'nx616j: Add 1080p60 video recording mode'.

Also needs the chi patches, see chiscan.py.
"""
from cam60.recipe import crop_mode

BLOBS = ['vendor/lib/camera/com.qti.sensormodule.nubia_imx519.bin']
FUNCTION = 'blob_fixup_imx519_1080p60'
COMMENT = """
Modes 4 and 5 (1936x1090@30/60, 2x2 binned) become a non-binned
3840x2160@60 crop from the sensor center, so 1080p video is scaled down from
full resolution pixels. Rows come from the 4096x2160 mode 3, the PLL and the
5984 Mbps CSI rate from the full size mode 0.
"""


def ops(m):
    result = []
    for mode, fps in ((5, 60.0), (4, 30.0)):
        result += crop_mode(mode, rows_from=3, pll_from=0, width=3840, height=2160, sensor_width=4656,
                            line_length=9600, frame_length=2299, pixel_clock=598400000,
                            expect={'width': 1936, 'height': 1090, 'fps': fps})
    return result
