# Lumen

**Send files between two devices using nothing but light.**

One screen strobes colour-coded frames. The other device's camera watches and rebuilds the file, byte for byte. No Wi-Fi, no Bluetooth, no cables, no server. The whole app is one static HTML file with zero dependencies.

<!--LIVE-->

![Lumen landing page: a live code card broadcasting a hidden message, with light rays behind it](docs/home.jpg)

## Try it

1. Open Lumen on a laptop, choose **Send a file** and drop in a photo.
2. Open it on your phone, choose **Receive** and point the camera at the laptop from 20–40 cm.
3. Hold steady for a few seconds. The file reappears on the phone, verified with SHA-256.

No second device? **Mirror mode** sends a picture from your laptop to itself by bouncing it off a mirror. And the card on the landing page is always broadcasting a hidden message: point a receiver at it.

> Browsers only open the camera on `https://` pages or `localhost`, so use the deployed link on phones.

| Transmit | Receive | Rebuilt |
|---|---|---|
| ![The transmitter strobing a red and cyan code](docs/transmit.jpg) | ![The receiver: the room in greyscale, the code in colour, blocks lighting up](docs/receive.jpg) | ![The rebuilt photo, verified with SHA-256](docs/done.jpg) |

![Receiving a photo: the camera locks on, blocks fill in, and the photo materialises](docs/demo.webp)

| Send setup | X-ray mode | Mirror mode | Hidden message |
|---|---|---|---|
| ![Choosing a file and a speed](docs/send.jpg) | ![Every point the decoder samples](docs/xray.jpg) | ![A laptop sending a picture to itself through a mirror](docs/mirror.jpg) | ![A phone catching the landing page's hidden message](docs/phone-message.jpg) |

## How it works

```
send     file → gzip if it helps → K blocks → fountain packets → Reed–Solomon → bits → coloured cells → screen
receive  camera → binarise → find 4 bullseyes → homography → sample every cell → Reed–Solomon → Gaussian elimination → file
```

**The frame.** An N×N grid of cells with a bullseye in each corner and two black-and-white header strips (session, mode, length) protected by their own Reed–Solomon code. A bullseye reads as the same 1:1:3:1:1 pattern along any line through its centre, so rotated, upside-down and mirrored views all decode.

**The light.** Cells carry 1 bit (black/white), 2 bits (an independent red channel and cyan channel) or 3 bits (red, green, blue). Each channel is compared with its own local average across neighbouring cells, so white balance, glare and exposure mostly cancel out. The data is whitened so that average always sits halfway between on and off.

**Inner code.** Every packet is its own Reed–Solomon codeword over GF(256) with about 24% parity, carrying one fountain symbol. A frame torn by the camera's rolling shutter still gives up its clean packets.

**Outer code.** A systematic random linear fountain over GF(2): first the raw blocks, then an endless stream of random XOR mixes. Any K independent packets, plus one or two extra, rebuild the file, in any order and from any starting point, so dropped frames cost nothing and a receiver can join mid-stream. The receiver runs Gaussian elimination as packets arrive, inside a Web Worker, and back-substitutes at the end.

**Verification.** Metadata packets carry the name, type, size, CRC-32 and a SHA-256 fingerprint. The receiver checks both before it shows the file.

## Modes

| Mode | Grid | Light | Strobe | Payload per frame | Peak speed |
|---|---|---|---|---:|---:|
| Steady | 40 × 40 | black / white, 1 bit | 6 fps | 108 B | 0.5 KB/s |
| Balanced | 56 × 56 | red / cyan, 2 bit | 10 fps | 480 B | 4.4 KB/s |
| Hyper | 64 × 64 | red / cyan, 2 bit | 12 fps | 672 B | 7.5 KB/s |
| Overdrive | 80 × 80 | RGB, 3 bit | 15 fps | 1,620 B | 23.3 KB/s |

Files up to about 1 MB work; light is slow, so smaller is nicer.

## Tested

- **`npm test`** (Node's built-in runner, about 5 s): Reed–Solomon correction limits, fountain reconstruction with packet loss and late joiners, encode → render → decode for every mode, and rotated, mirrored and tilted views.
- **Camera simulator** (`tools/camera-sim`): renders real transmitter frames, photographs them the way a handheld phone would (perspective and shake, lens distortion, focus and motion blur, colour crosstalk, glare, sensor noise, rolling-shutter tearing) and runs the real decoder on the result. Effective speed:

| Simulated camera | Steady | Balanced | Hyper | Overdrive |
|---|---:|---:|---:|---:|
| Close, sharp, steady | 0.5 KB/s | 4.4 KB/s | 7.5 KB/s | 22.8 KB/s |
| Tilted, some glare and blur | 0.5 KB/s | 4.4 KB/s | 7.5 KB/s | 22.8 KB/s |
| Far, strong tilt, glare, shaky hand | 0.5 KB/s | 4.4 KB/s | 6.8 KB/s | 5.3 KB/s |
| Soft, noisy laptop webcam | 0.5 KB/s | 4.4 KB/s | 7.5 KB/s | 19.3 KB/s |

Every run rebuilt the file identical byte for byte, and the speeds include the time to lock on. Overdrive wins with a steady, sharp camera, but in rough conditions Hyper is the faster bet.

- **End to end in headless Chrome**, with the simulated camera fed in as a fake webcam: a 21 KB JPEG came back identical byte for byte in 5–8 s on Balanced.

These numbers come from simulation. Real phones will vary with the camera, distance, screen brightness and how steady the hand is.

## Run locally

```bash
npm start   # http://localhost:5173 (the camera works on localhost)
npm test    # codec tests
```

Camera simulator (optional; needs Python with `numpy` and `opencv-python`):

```bash
node tools/camera-sim/encode.mjs photo.jpg image/jpeg balanced out/demo
python3 tools/camera-sim/camsim.py --prefix out/demo --scen medium --frames 300 | node tools/camera-sim/decode.mjs out/demo
```

## Project structure

```
index.html              the whole app: UI, transitions, codec and decoder worker
test/codec.test.mjs     codec tests; load-codec.mjs pulls the codec straight out of index.html
tools/camera-sim/       encode a file → simulate a phone camera → decode
docs/                   screenshots
```

Deploys as a static site anywhere (Vercel, GitHub Pages, Netlify) with no build step.

> The transmitting screen strobes. If flashing light bothers you, look away from it while it runs.
