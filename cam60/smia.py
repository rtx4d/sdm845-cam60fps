"""SMIA / Sony IMX register map helpers.

Sony sensors use the standard SMIA++ layout for timing, cropping, binning and
the PLL. Samsung (S5K) and OmniVision sensors don't, describe() returns None
for them.
"""

FLL, LLPCK = 0x0340, 0x0342
X_START, Y_START, X_END, Y_END = 0x0344, 0x0346, 0x0348, 0x034A
X_OUT, Y_OUT = 0x034C, 0x034E
DIG_X, DIG_Y, DIG_W, DIG_H = 0x0408, 0x040A, 0x040C, 0x040E
BINNING, BINNING_TYPE = 0x0900, 0x0901
VT_PIX_DIV, VT_SYS_DIV, PRE_DIV, PLL_MULT = 0x0301, 0x0303, 0x0305, 0x0306
OP_SYS_DIV, OP_PRE_DIV, OP_MULT, PLL_MODE = 0x030B, 0x030D, 0x030E, 0x0310
LINK_RATE = 0x0820

PLL_REGS = (0x0301, 0x0303, 0x0305, 0x0306, 0x0307, 0x0309, 0x030B, 0x030D, 0x030E, 0x030F,
            0x0310, 0x0820, 0x0821, 0x0822, 0x0823)
WINDOW_REGS = (*range(0x0344, 0x0350), *range(0x0408, 0x0410))


def r16(regs, addr):
    if addr in regs and addr + 1 in regs:
        return (regs[addr] << 8) | regs[addr + 1]
    return None


def describe(regs, mclk=24.0):
    """Timing and PLL summary of a register list, None if it isn't SMIA."""
    if r16(regs, FLL) is None or r16(regs, LLPCK) is None or r16(regs, X_OUT) is None:
        return None
    d = {
        'frame_length': r16(regs, FLL),
        'line_length': r16(regs, LLPCK),
        'output': (r16(regs, X_OUT), r16(regs, Y_OUT)),
        'analog': (r16(regs, X_START), r16(regs, Y_START), r16(regs, X_END), r16(regs, Y_END)),
        'digital': (r16(regs, DIG_X), r16(regs, DIG_Y), r16(regs, DIG_W), r16(regs, DIG_H)),
        'binning': regs.get(BINNING, 0) and regs.get(BINNING_TYPE),
    }
    pre, mult = regs.get(PRE_DIV), r16(regs, PLL_MULT)
    if pre and mult:
        d['vt_vco'] = mclk / pre * mult
        if regs.get(VT_PIX_DIV) and regs.get(VT_SYS_DIV):
            d['vt_clk'] = d['vt_vco'] / (regs[VT_PIX_DIV] * regs[VT_SYS_DIV])
            d['vt_div'] = regs[VT_PIX_DIV] * regs[VT_SYS_DIV]
    op_pre, op_mult = regs.get(OP_PRE_DIV), r16(regs, OP_MULT)
    if regs.get(PLL_MODE) and op_pre and op_mult:
        d['op_vco'] = mclk / op_pre * op_mult  # separate output PLL
    if r16(regs, LINK_RATE):
        d['link_mbps'] = r16(regs, LINK_RATE)
    return d


def binning_text(value):
    if not value:
        return '1x1'
    return '%dx%d' % (value >> 4, value & 0xF)
