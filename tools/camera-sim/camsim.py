"""Phone/webcam simulator for Lumen frames.

Renders transmitter frames onto a virtual screen, then photographs that screen
the way a real handheld camera would: perspective pose and hand shake, lens
barrel distortion, optical and motion blur, colour crosstalk and white balance,
exposure and gamma, glare, vignetting, sensor noise, and rolling-shutter
tearing between consecutive transmitter frames.

Streams raw 1280x720 RGBA frames to stdout (pipe into decode.mjs), or writes a
.y4m video with --y4m that Chrome can use as a fake webcam:
  --use-fake-device-for-media-stream --use-file-for-fake-video-capture=cam.y4m

Scenarios: easy, medium, hard, webcam. Needs: pip install numpy opencv-python
"""
import argparse, json, math, sys
import numpy as np
import cv2

SCEN = {
    #            cover  sigma motion noise persp  rot  k1     glare  expo  readout xtalk  wb
    'easy':   dict(cover=.78, sigma=.7, motion=1., noise=2., persp=.04, rot=4, k1=-.03, glare=0., expo=.008, readout=.020, xtalk=.06, wb=.05),
    'medium': dict(cover=.62, sigma=1.0, motion=2., noise=4., persp=.09, rot=12, k1=-.06, glare=.18, expo=.012, readout=.025, xtalk=.12, wb=.12),
    'hard':   dict(cover=.52, sigma=1.35, motion=3., noise=6., persp=.14, rot=22, k1=-.10, glare=.32, expo=.016, readout=.030, xtalk=.18, wb=.18),
    'webcam': dict(cover=.45, sigma=1.6, motion=1.5, noise=7., persp=.06, rot=3, k1=-.04, glare=.1, expo=.020, readout=.033, xtalk=.15, wb=.15),
}
PAL = np.array([[0, 0, 0], [0, 0, 255], [0, 255, 0], [0, 255, 255], [255, 0, 0], [255, 0, 255], [255, 255, 0], [255, 255, 255]], np.uint8)


def finder_overlay(N, px, Q=2):
    S = (N + 2 * Q) * px
    dark = np.zeros((S, S), np.float32)
    mask = np.zeros((S, S), bool)
    ss = (np.arange(4) + .5) / 4
    for fx, fy in [(3.5, 3.5), (N - 3.5, 3.5), (N - 3.5, N - 3.5), (3.5, N - 3.5)]:
        cx, cy, rr = (fx + Q) * px, (fy + Q) * px, 3.6 * px
        y0, y1, x0, x1 = int(math.floor(cy - rr)), int(math.ceil(cy + rr)) + 1, int(math.floor(cx - rr)), int(math.ceil(cx + rr)) + 1
        ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        acc = np.zeros_like(ys)
        for sy in ss:
            for sx in ss:
                d = np.hypot(xs + sx - cx, ys + sy - cy) / px
                acc += ((d < 1.5) | ((d >= 2.5) & (d < 3.5))).astype(np.float32)
        dark[y0:y1, x0:x1] = acc / 16
        mask[y0:y1, x0:x1] = True
    return dark, mask


class Screen:
    def __init__(self, cells, N, sw=1440, sh=900, code_frac=.86):
        self.cells, self.N = cells, N
        S_cells = N + 4
        self.px = max(2, int(sh * code_frac) // S_cells)
        self.S = S_cells * self.px
        self.sw, self.sh = sw, sh
        self.ox, self.oy = (sw - self.S) // 2, (sh - self.S) // 2
        self.dark, self.mask = finder_overlay(N, self.px)
        self.cache = {}

    def frame(self, i):
        if i in self.cache:
            return self.cache[i]
        N, px = self.N, self.px
        cells = self.cells[i % len(self.cells)]
        code = np.full((self.S, self.S, 3), 255, np.uint8)
        col = PAL[cells.reshape(N, N)]
        code[2 * px:(2 + N) * px, 2 * px:(2 + N) * px] = np.repeat(np.repeat(col, px, 0), px, 1)
        v = (255 * (1 - self.dark[self.mask])).astype(np.uint8)
        code[self.mask] = v[:, None]
        scr = np.empty((self.sh, self.sw, 3), np.uint8)
        scr[:] = (22, 22, 24)
        scr[self.oy:self.oy + self.S, self.ox:self.ox + self.S] = code
        if len(self.cache) > 6:
            self.cache.pop(next(iter(self.cache)))
        self.cache[i] = scr
        return scr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', required=True)
    ap.add_argument('--scen', default='medium')
    ap.add_argument('--frames', type=int, default=300)
    ap.add_argument('--w', type=int, default=1280)
    ap.add_argument('--h', type=int, default=720)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--fps', type=float, default=0)
    ap.add_argument('--y4m', default='')
    ap.add_argument('--png', default='')
    ap.add_argument('--mirror', action='store_true')
    ap.add_argument('--start', type=int, default=0)
    a = ap.parse_args()
    meta = json.load(open(a.prefix + '.json'))
    N = meta['N']
    cells = np.fromfile(a.prefix + '.cells', np.uint8).reshape(-1, N * N)
    fps_tx = a.fps or meta['fps']
    sc = SCEN[a.scen]
    rng = np.random.default_rng(a.seed)
    scr = Screen(cells, N)
    W, H = a.w, a.h
    SS = 2  # supersample factor for the warp

    # ── pose: where the code sits in the camera frame
    code_px = sc['cover'] * H
    scale = code_px / scr.S
    th = math.radians(rng.uniform(-sc['rot'], sc['rot']))
    cxc, cyc = W / 2 + rng.uniform(-.08, .08) * W, H / 2 + rng.uniform(-.06, .06) * H
    src = np.float32([[0, 0], [scr.sw, 0], [scr.sw, scr.sh], [0, scr.sh]])
    code_c = np.float32([scr.ox + scr.S / 2, scr.oy + scr.S / 2])

    def base_dst(dx=0, dy=0, dth=0):
        pts = []
        c, s = math.cos(th + dth), math.sin(th + dth)
        for x, y in src:
            vx, vy = (x - code_c[0]) * scale, (y - code_c[1]) * scale
            pts.append([cxc + dx + c * vx - s * vy, cyc + dy + s * vx + c * vy])
        return np.float32(pts)

    pj = rng.uniform(-1, 1, (4, 2)).astype(np.float32) * sc['persp'] * code_px

    # lens distortion map (barrel), normalised to half diagonal
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    nx, ny = (xs - W / 2) / (math.hypot(W, H) / 2), (ys - H / 2) / (math.hypot(W, H) / 2)
    r2 = nx * nx + ny * ny
    f = 1 + sc['k1'] * r2
    mapx = (nx * f) * (math.hypot(W, H) / 2) + W / 2
    mapy = (ny * f) * (math.hypot(W, H) / 2) + H / 2
    vign = (1 - .25 * r2)[..., None].astype(np.float32)

    M = np.eye(3, dtype=np.float32) * (1 - sc['xtalk']) + sc['xtalk'] / 2 * (1 - np.eye(3, dtype=np.float32))
    M += rng.uniform(-.03, .03, (3, 3)).astype(np.float32)
    wb = (1 + rng.uniform(-sc['wb'], sc['wb'], 3)).astype(np.float32)
    gain = rng.uniform(.85, 1.1)
    gx, gy, gr = rng.uniform(.2, .8) * W, rng.uniform(.2, .8) * H, rng.uniform(.15, .3) * W
    glare = (sc['glare'] * np.exp(-(((xs - gx) ** 2 + (ys - gy) ** 2) / (2 * gr * gr))))[..., None].astype(np.float32)

    lin = (np.arange(256, dtype=np.float32) / 255) ** 2.2
    shake = np.zeros(3)
    phase = rng.uniform(0, 1 / fps_tx)
    y4m = open(a.y4m, 'wb') if a.y4m else None
    if y4m:
        y4m.write(f'YUV4MPEG2 W{W} H{H} F30:1 Ip A1:1 C420jpeg\n'.encode())
    out = sys.stdout.buffer

    def shot(i, dst):
        Hm = cv2.getPerspectiveTransform(src, dst * SS)
        big = cv2.warpPerspective(scr.frame(i), Hm, (W * SS, H * SS), flags=cv2.INTER_LINEAR, borderValue=(10, 10, 11))
        return cv2.resize(big, (W, H), interpolation=cv2.INTER_AREA)

    for k in range(a.frames):
        t = k / 30.0
        shake = shake * .85 + rng.normal(0, 1, 3) * np.array([1.2, 1.2, .002]) * sc['motion'] / 2
        dst = base_dst(shake[0], shake[1], shake[2]) + pj
        # rolling shutter: row y exposes over [t + y/H*readout, ... + expo]
        rows = np.arange(H, dtype=np.float64)
        t_start = t + phase + rows / H * sc['readout']
        i0 = np.floor(t_start * fps_tx).astype(int) + a.start
        t_end = t_start + sc['expo']
        i1 = np.floor(t_end * fps_tx).astype(int) + a.start
        wnext = np.where(i1 > i0, (t_end - (i1 - a.start) / fps_tx) / sc['expo'], 0.0).astype(np.float32)
        a_idx = int(i0.min())
        img = shot(a_idx, dst).astype(np.float32)
        if (wnext > 0).any() or i0.max() > a_idx:
            nxt = shot(a_idx + 1, dst).astype(np.float32)
            wv = np.where(i0 > a_idx, 1.0, wnext).astype(np.float32)[:, None, None]
            img = img * (1 - wv) + nxt * wv
        # motion blur along shake direction
        ml = int(round(abs(rng.normal(0, sc['motion'] / 2))))
        if ml >= 2:
            ang = rng.uniform(0, math.pi)
            kern = np.zeros((ml * 2 + 1, ml * 2 + 1), np.float32)
            cv2.line(kern, (int(ml - ml * math.cos(ang)), int(ml - ml * math.sin(ang))), (int(ml + ml * math.cos(ang)), int(ml + ml * math.sin(ang))), 1, 1)
            kern /= kern.sum()
            img = cv2.filter2D(img, -1, kern)
        img = cv2.remap(img, mapx, mapy, cv2.INTER_LINEAR, borderValue=(10, 10, 11))
        img = cv2.GaussianBlur(img, (0, 0), sc['sigma'])
        L = lin[np.clip(img, 0, 255).astype(np.uint8)]
        L = L @ M.T * wb * gain
        L = L * vign + glare
        g = np.clip(L, 0, 1) ** (1 / 2.2) * 255
        g += rng.normal(0, sc['noise'], g.shape).astype(np.float32)
        rgb = np.clip(g, 0, 255).astype(np.uint8)
        if a.mirror:
            rgb = rgb[:, ::-1]
        if a.png and k % 50 == 0:
            cv2.imwrite(f'{a.png}_{k:04d}.png', cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        if y4m:
            yuv = cv2.cvtColor(rgb, cv2.COLOR_RGB2YUV_I420)
            y4m.write(b'FRAME\n'); y4m.write(yuv.tobytes())
        else:
            rgba = np.dstack([rgb, np.full((H, W), 255, np.uint8)])
            out.write(rgba.tobytes())
    if y4m:
        y4m.close()


if __name__ == '__main__':
    main()
