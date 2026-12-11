"""Nubia Red Magic Mars (nx619j), IMX519: 'nx619j: Add 1080p60 video recording mode'.

Same edit as nx616j, also needs the chi patches, see chiscan.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from nubia_nx616j import COMMENT, FUNCTION, ops  # noqa: E402,F401

BLOBS = ['vendor/lib/camera/com.qti.sensormodule.nubia_nx619_imx519.bin']
