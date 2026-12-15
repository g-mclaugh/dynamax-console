"""How fast is this PC at the map read? Times the steps of the lair map scroll on synthetic 1080p frames (nothing from the game needed).

    python tools/check_speed.py

The map gives about 15 s to choose a path. The scroll is followed frame by frame (needs >= ~8 frames a second to never lose it), a keyframe is
stitched per ~100 px, and when the camera reaches the boss the picture is read. Send the printout with a diagnostics zip if the map is slow."""
import os
import platform
import sys
import time

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import lairmap  # noqa: E402


def main():
    pic = cv2.imread(os.path.join(ROOT, 'tests', 'lair_pics', 'good_run_222630.jpg'))
    h, w = pic.shape[:2]
    frames = []
    for y in range(h - 540 - 5, 5, -40):            # 40 px a step of the 960x540 view, scaled up to 1080p like a capture card frame
        frames.append(cv2.resize(pic[y:y + 540, :], (1920, 1080), interpolation=cv2.INTER_LINEAR))
    frames = frames[:40]
    od = lairmap.Odometer()
    t0 = time.perf_counter()
    for f in frames:
        od.update(f)
    per = (time.perf_counter() - t0) / len(frames)
    t0 = time.perf_counter()
    for f in frames[:10]:
        cv2.resize(f, (1280, 720)); cv2.resize(f, (960, 540), interpolation=cv2.INTER_AREA)
    resize = (time.perf_counter() - t0) / 10
    st = lairmap.Stitcher()
    t0 = time.perf_counter()
    for i, f in enumerate(frames[::2]):
        st.add_key(cv2.resize(f, (960, 540), interpolation=cv2.INTER_AREA), -80.0 * i, 0)
    key = (time.perf_counter() - t0) / len(frames[::2])
    pic2 = st.picture()
    t0 = time.perf_counter()
    r = lairmap.analyse(pic) if pic2 is not None else None
    ana = time.perf_counter() - t0
    follow = per + 0.3 * resize
    print('Python %s, OpenCV %s, %s, %d cores' % (platform.python_version(), cv2.__version__, platform.processor() or platform.machine(), os.cpu_count() or 0))
    print('follow the scroll : %5.1f ms a frame  -> %4.0f frames/s (needs >= 8)' % (follow * 1000, 1 / follow))
    print('keyframe stitch   : %5.1f ms each (about 14 a scroll)' % (key * 1000))
    print('read the picture  : %5.2f s' % ana)
    ok = 1 / follow >= 8 and key < 0.3 and ana < 3
    print('verdict: %s' % ('fast enough for the 15 s map choice' if ok else 'SLOW: close other programs, or send this printout'))


if __name__ == '__main__':
    main()
