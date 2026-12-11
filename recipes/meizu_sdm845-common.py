"""Meizu 16th / 16th Plus (m1882, m1892), IMX380: 'sdm845-common: Add 1080p60 video recording mode'.

Also needs the tuned and chi patches of the commit.
"""
BLOBS = ['vendor/lib/camera/com.qti.sensormodule.primax_imx380.bin']
FUNCTION = 'blob_fixup_imx380_1080p60'
COMMENT = """
Mode 2 (2024x1520@30, unused) becomes the 1280x720@120 HFR mode 3. Mode 3
becomes a non-binned 3840x2160@60 crop (the 4K mode 1 window) of the full
size mode 0 readout. The sensor needs a 25% faster pixel clock for it (PLL
1200 -> 1500 MHz) and a 5609 Mbps CSI link. Drop its PDAF stream, PD
processing can't keep up with 60 fps.
"""
WINDOW = [*range(0x0344, 0x0350), *range(0x0408, 0x0410), *range(0x38B4, 0x38BC)]


def ops(m):
    return [
        ('copy_mode', 2, 3),
        ('capability', 2, 1),
        ('expect', 3, {'streams': 2, 'line_length': 2976, 'frame_length': 1344, 'pixel_clock': 240000000,
                       'hbin': 2, 'vbin': 2, 'fps': 120.0, 'x': 368, 'y': 396, 'width': 1280, 'height': 720}),
        ('regs_from', 3, 0, None),
        ('regs_from', 3, 1, WINDOW),
        ('regs', 3, {0x0307: 0xFA, 0x030F: 0x99, 0x0820: 0x15, 0x0821: 0xE9, 0x0340: 0x08, 0x0341: 0xA8,
                     0x0202: 0x08, 0x0203: 0x80}),
        ('record', 3, {'streams': 1, 'line_length': 4512, 'frame_length': 2216, 'pixel_clock': 560900000,
                       'hbin': 1, 'vbin': 1, 'fps': 60.01}),
        ('stream', 3, 0, {'x': 96, 'y': 432, 'width': 3840, 'height': 2160}),
        ('stream', 3, 1, {'width': 3840}),
        ('capability', 3, 0),
    ]
