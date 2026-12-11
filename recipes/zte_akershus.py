"""ZTE Axon 9 Pro (akershus), IMX363: 'akershus: Add 1080p60 video recording mode'.

Same register list as trident. Also needs the chi and camera.qcom.so patches,
see chiscan.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from smartisan_trident import IMX363_4032x2272_60, TIMING  # noqa: E402

BLOBS = ['vendor/lib/camera/com.qti.sensormodule.zte_imx363_3spi.bin',
         'vendor/lib/camera/com.qti.sensormodule.zte_imx363_ak7374.bin',
         'vendor/lib/camera/com.qti.sensormodule.zte_imx363_hz.bin',
         'vendor/lib/camera/com.qti.sensormodule.zte_imx363_hz_invens.bin']
FUNCTION = 'blob_fixup_imx363_1080p60'
COMMENT = """
Mode 1 (2016x1512 binned, 4:3 preview only) becomes a non-binned
4032x2272@60 mode (Xiaomi imx363 mode 7), so video up to 4K is taken from
the full sensor width instead of the soft 2x2 binned 1080p modes.
"""


def ops(m):
    return [
        ('regs', 1, IMX363_4032x2272_60),
        ('stream', 1, 0, {'width': 4032, 'height': 2272}),
        ('stream', 1, 1, {'width': 4032, 'height': 568}),
        ('record', 1, TIMING),
    ]
