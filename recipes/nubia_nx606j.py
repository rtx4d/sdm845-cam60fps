"""Nubia Z18 (nx606j), IMX499: 'nx606j: Add 1080p60 video recording mode'.

Also needs the chi patches, see chiscan.py.
"""
from cam60.recipe import crop_mode

BLOBS = ['vendor/lib/camera/com.qti.sensormodule.nubia_imx499.bin']
FUNCTION = 'blob_fixup_imx499_1080p60'
COMMENT = """
Mode 6 (1920x1080@30, 2x2 binned) becomes a non-binned 3840x2160@60 crop
from the sensor center, so 1080p video is scaled down from full resolution
pixels. Rows and PDAF come from the 4096x2160 mode 3, the 6000 Mbps CSI rate
from the full size mode 0. The line length can't go below the full width
one, so the VT clock is raised (VCO 1590 -> 2046 MHz), and the output pixel
clock, which the IFE clock follows, is raised to keep up with the CSI rate.
"""


def ops(m):
    return crop_mode(6, rows_from=3, pll_from=0, width=3840, height=2160, sensor_width=4656,
                     line_length=5120, frame_length=2220, pixel_clock=780000000,
                     analog_crop=False, pll={0x0306: 341}, pd_from=3,
                     expect={'width': 1920, 'height': 1080, 'fps': 30.0})
