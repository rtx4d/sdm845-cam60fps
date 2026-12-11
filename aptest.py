#!/usr/bin/env python3
"""Drive Aperture (LineageOS camera) over adb and measure the recordings.

usage: aptest.py SERIAL CMD...

  video | photo          (re)start Aperture in that mode
  q=1080p q=2160p ...    video quality
  fps=30 fps=60          video frame rate
  flip                   switch between front and back camera
  rec=SECONDS:TAG        record, pull TAG.mp4 and TAG.log (logcat), print the
                         frame rate, frame interval histogram, video bitrate
                         and the number of duplicated frames
  shot:TAG               take a photo, pull TAG.jpg
  mp4=FILE               only measure an existing recording

e.g. aptest.py 3eb36e9f video q=1080p fps=60 rec=10:p60 q=2160p fps=30 rec=6:uhd30

Environment: ADB (default adb), FFMPEG (default ffmpeg). Keep the screen on
(svc power stayon true) and the camera permissions granted. A fresh Aperture
start uses the last camera, check `dumpsys media.camera | grep open`.
"""
import os
import re
import struct
import subprocess
import sys
import time

ADB = os.environ.get('ADB', 'adb')
FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
DCIM = '/sdcard/DCIM/Camera/'


# mp4 parsing

def boxes(d, o, e):
    while o < e:
        size, kind = struct.unpack_from('>I4s', d, o)
        header = 8
        if size == 1:
            size = struct.unpack_from('>Q', d, o + 8)[0]
            header = 16
        if size == 0:
            size = e - o
        yield kind.decode('latin1'), o + header, o + size
        o += size


def find(d, o, e, path):
    for kind, a, b in boxes(d, o, e):
        if kind == path[0]:
            if len(path) == 1:
                yield a, b
            else:
                yield from find(d, a, b, path[1:])


def video_track(d):
    for ta, tb in find(d, 0, len(d), ['moov', 'trak']):
        hdlr = next(find(d, ta, tb, ['mdia', 'hdlr']))
        if d[hdlr[0] + 8 : hdlr[0] + 12] == b'vide':
            return ta, tb
    raise ValueError('no video track')


def measure(path):
    d = open(path, 'rb').read()
    ta, tb = video_track(d)
    mdhd = next(find(d, ta, tb, ['mdia', 'mdhd']))
    if d[mdhd[0]] == 0:
        scale, duration = struct.unpack_from('>II', d, mdhd[0] + 12)
    else:
        scale, duration = struct.unpack_from('>IQ', d, mdhd[0] + 20)
    stts = next(find(d, ta, tb, ['mdia', 'minf', 'stbl', 'stts']))
    n = struct.unpack_from('>I', d, stts[0] + 4)[0]
    entries = [struct.unpack_from('>II', d, stts[0] + 8 + 8 * i) for i in range(n)]
    frames = sum(c for c, _ in entries)
    tkhd = next(find(d, ta, tb, ['tkhd']))
    w, h = struct.unpack_from('>II', d, tkhd[1] - 8)
    stsz = next(find(d, ta, tb, ['mdia', 'minf', 'stbl', 'stsz']))
    fixed, count = struct.unpack_from('>II', d, stsz[0] + 4)
    total = fixed * count if fixed else sum(struct.unpack_from('>%dI' % count, d, stsz[0] + 12))
    seconds = duration / scale
    top = sorted(entries, key=lambda x: -x[0])[:4]
    print('%s %dx%d %d frames %.2fs %.2f fps, %.1f Mbps, frame intervals (count, ms) %s' % (
        path, w >> 16, h >> 16, frames, seconds, frames / seconds, total * 8 / seconds / 1e6,
        [(c, round(t * 1000 / scale, 2)) for c, t in top]))


def duplicates(path, seconds=6, w=160, h=90):
    """Consecutive frames that are almost the same: a 30 fps sensor behind a 60 fps stream."""
    raw = subprocess.run([FFMPEG, '-v', 'error', '-i', path, '-t', str(seconds), '-vf',
                          'scale=%d:%d,format=gray' % (w, h), '-f', 'rawvideo', '-'],
                         capture_output=True).stdout
    frames = [raw[i * w * h : (i + 1) * w * h] for i in range(len(raw) // (w * h))]
    diffs = [sum(abs(a - b) for a, b in zip(frames[i], frames[i - 1])) / (w * h) for i in range(1, len(frames))]
    if diffs:
        print('  %d near-identical consecutive frames of %d, median difference %.2f' % (
            sum(1 for x in diffs if x < 0.05), len(frames), sorted(diffs)[len(diffs) // 2]))


# Aperture

class Phone:
    def __init__(self, serial):
        self.adb = [ADB, '-s', serial]

    def sh(self, cmd):
        return subprocess.run(self.adb + ['shell', cmd], capture_output=True).stdout.decode('utf-8', 'replace')

    def pull(self, src, dst):
        subprocess.run(self.adb + ['pull', src, dst], capture_output=True)

    def ui(self):
        xml = self.sh('uiautomator dump /sdcard/ui.xml >/dev/null; cat /sdcard/ui.xml')
        nodes = {}
        for m in re.finditer(r'<node [^>]*>', xml):
            a = m.group(0)
            get = lambda k: (re.search(k + r'="([^"]*)"', a) or [None, ''])[1]  # noqa: E731
            b = list(map(int, re.findall(r'\d+', get('bounds'))))
            center = ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2) if b else None
            rid, text = get('resource-id').split('/')[-1], get('text')
            if rid:
                nodes.setdefault(rid, (center, text))
        return nodes

    def tap(self, xy):
        self.sh('input tap %d %d' % xy)
        time.sleep(1.2)

    def settings_bar(self):
        n = self.ui()
        if not any(k in n for k in ('videoFrameRateButton', 'videoQualityButton', 'aspectRatioButton')):
            self.tap(n['proButton'][0])
            n = self.ui()
        return n

    def cycle(self, rid, want):
        for _ in range(6):
            n = self.settings_bar()
            if n[rid][1] == want:
                return
            self.tap(n[rid][0])
        raise SystemExit('cannot set %s to %s' % (rid, want))

    def listing(self, ext):
        return set(self.sh('ls %s | grep %s$' % (DCIM, ext)).split())

    def newest(self, ext, before):
        for _ in range(10):
            new = self.listing(ext) - before
            if new:
                return DCIM + sorted(new)[-1]
            time.sleep(1)
        raise SystemExit('no new .%s' % ext)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    phone = Phone(sys.argv[1])
    for cmd in sys.argv[2:]:
        if cmd in ('video', 'photo'):
            action = 'VIDEO_CAMERA' if cmd == 'video' else 'STILL_IMAGE_CAMERA'
            phone.sh('am force-stop org.lineageos.aperture; am start -n org.lineageos.aperture/.CameraLauncher '
                     '-a android.media.action.%s >/dev/null' % action)
            time.sleep(5)
        elif cmd.startswith('fps='):
            phone.cycle('videoFrameRateButton', cmd[4:] + ' FPS')
        elif cmd.startswith('q='):
            phone.cycle('videoQualityButton', cmd[2:])
        elif cmd == 'flip':
            phone.tap(phone.ui()['flipCameraButton'][0])
            time.sleep(2)
        elif cmd.startswith('rec='):
            seconds, tag = cmd[4:].split(':')
            n = phone.ui()
            phone.sh('logcat -c')
            before = phone.listing('mp4')
            phone.tap(n['shutterButton'][0])
            time.sleep(int(seconds))
            phone.tap(n['shutterButton'][0])
            time.sleep(3)
            phone.pull(phone.newest('mp4', before), tag + '.mp4')
            with open(tag + '.log', 'w', errors='replace') as f:
                f.write(subprocess.run(phone.adb + ['logcat', '-d'], capture_output=True, text=True,
                                       errors='replace').stdout)
            measure(tag + '.mp4')
            duplicates(tag + '.mp4')
        elif cmd.startswith('shot:'):
            tag = cmd[5:]
            before = phone.listing('jpg')
            phone.tap(phone.ui()['shutterButton'][0])
            time.sleep(4)
            phone.pull(phone.newest('jpg', before), tag + '.jpg')
            print('%s.jpg pulled' % tag)
        elif cmd.startswith('mp4='):
            measure(cmd[4:])
            duplicates(cmd[4:])
        else:
            sys.exit('unknown command %s' % cmd)


if __name__ == '__main__':
    main()
