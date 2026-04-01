
# FrameWise Desktop — Build & Deploy Guide

> One download. Zero configuration. AI runs on the user's own machine.
> Photos never leave their device. You monetise via in-app ads.

---

## Architecture Overview

```
FrameWise.exe / FrameWise.app
│
├── Electron (the window, the UI shell)
│   ├── main.js          — launches Python engine, creates window
│   ├── preload.js       — secure Node↔UI bridge
│   └── splash.html      — loading screen while Python starts
│
└── framewise_engine (bundled Python binary — no Python install needed)
    ├── Flask server     — serves the UI on localhost:47821
    ├── CLIP model       — AI photo scoring (150MB, bundled)
    ├── OpenCV           — sharpness, blur, face detection
    └── static/          — the HTML/CSS/JS app UI
```

**User experience:**
1. Double-click FrameWise
2. Splash screen shows for ~3 seconds while Python warms up
3. App window opens — drag photos in
4. AI processes locally — albums saved to Desktop
5. User opens their albums folder

---

## Project Structure

```
framewise_desktop/
├── package.json              ← Electron + electron-builder config
├── electron/
│   ├── main.js               ← Electron main process
│   ├── preload.js            ← Secure IPC bridge
│   └── splash.html           ← Startup loading screen
├── engine/
│   ├── app.py                ← Flask + CLIP + OpenCV AI engine
│   ├── framewise_engine.spec ← PyInstaller build spec
│   ├── requirements.txt      ← Python deps
│   └── static/
│       └── index.html        ← App UI (served by Flask locally)
├── assets/
│   ├── icon.png              ← App icon (1024×1024)
│   ├── icon.ico              ← Windows icon
│   └── icon.icns             ← macOS icon
└── website/
    └── index.html            ← Marketing/download page
```

---

## Step 1 — Build the Python Engine

Do this once on each target platform (Windows for .exe, Mac for Mac binary).

```bash
cd engine

# Install Python deps
pip install -r requirements.txt

# Pre-download CLIP model (required before bundling)
python -c "import clip; clip.load('ViT-B/32')"

# Bundle with PyInstaller
pyinstaller framewise_engine.spec

# Output: engine/dist/framewise_engine/ (folder with the binary)
```

**On Windows**, output is `engine/dist/framewise_engine/framewise_engine.exe`
**On macOS**, output is `engine/dist/framewise_engine/framewise_engine`

---

## Step 2 — Build the Electron Installer

```bash
# From the project root
npm install

# Windows (.exe NSIS installer)
npm run build:win

# macOS (.dmg)
npm run build:mac

# Both platforms (requires Mac for Mac build)
npm run build:all
```

Output:
- `dist/FrameWise Setup 1.0.0.exe`  ← Windows installer (~550MB)
- `dist/FrameWise-1.0.0.dmg`        ← macOS disk image (~550MB)

---

## Step 3 — Publish to GitHub Releases

```bash
# Tag the release
git tag v1.0.0
git push origin v1.0.0

# Upload the installers to GitHub Releases manually, or use:
npm run build:all  # electron-builder auto-publishes if GH_TOKEN is set
```

Users download from:
- `https://github.com/dheerajkd9/FrameWise.AI/releases/download/v1.0.0/FrameWise-Setup-Windows.exe`
- `https://github.com/dheerajkd9/FrameWise.AI/releases/download/v1.0.0/FrameWise-macOS.dmg`

---

## Step 4 — Deploy Marketing Website

The `website/index.html` is the public-facing download page.

Deploy free on GitHub Pages:
```bash
# Copy website to gh-pages branch or docs/ folder
cp website/index.html docs/index.html
git add docs/
git commit -m "Deploy marketing site"
git push
# Enable Pages in repo Settings → Pages → /docs
```

Live at: `https://dheerajkd9.github.io/FrameWise.AI`

---

## How Ads Work (Your Revenue Model)

The in-app UI (`engine/static/index.html`) contains two ad slots:

```html
<!-- Replace these placeholders with real AdSense units: -->
<div class="ad-slot">📢 Advertisement</div>
```

Because the UI is an HTML page loaded inside Electron via a local Flask server,
**Google AdSense will NOT work** (it requires a real domain).

### Better alternatives for in-app ads:

| Option | How | Revenue |
|---|---|---|
| **Carbon Ads** | Developer-focused, works in apps | ~$2-5 CPM |
| **EthicalAds** | Privacy-focused, works offline | ~$1-3 CPM |
| **Direct sponsorship** | "Powered by [wedding vendor]" | Fixed fee |
| **Your own ads** | Promote your other products | Free |

### Best monetisation strategy for a desktop app:

```
Free tier:          Process up to 100 photos
                    Shows sponsor banner during processing

Pro ($4.99 once):   Unlimited photos
                    No banner
                    Priority processing
```

A Stripe payment link takes 10 minutes to set up. Even 100 sales/month = $499.

---

## Python Requirements

```
# engine/requirements.txt
flask==3.0.3
flask-cors==4.0.1
Pillow==10.3.0
opencv-python==4.9.0.80
numpy==1.26.4
torch==2.3.0        # CPU-only for smaller bundle
torchvision==0.18.0
git+https://github.com/openai/CLIP.git
ftfy==6.2.0
regex==2024.5.15
pyinstaller==6.7.0
```

**Important:** Use `torch` CPU-only to keep installer size manageable:
```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```
This keeps the bundle ~550MB instead of ~2GB with CUDA.

---

## Performance by Hardware

| Device | 200 photos | 500 photos |
|---|---|---|
| MacBook M1/M2/M3 (MPS) | ~3 min | ~7 min |
| MacBook Intel i7 | ~7 min | ~17 min |
| Windows i7 + 16GB | ~6 min | ~15 min |
| Windows i5 + 8GB | ~12 min | ~30 min |
| Old laptop (i3/4GB) | ~25 min | ~60 min |

GPU acceleration (NVIDIA CUDA) would cut these times by ~3x,
but adds ~1.5GB to the installer. Not worth it for v1.

Apple Silicon (M-series) uses MPS acceleration automatically — no extra config.

---

## Troubleshooting Common Build Issues

**PyInstaller `RecursionError`:**
Add `import sys; sys.setrecursionlimit(5000)` at top of app.py before packaging.

**CLIP model not found in bundle:**
Make sure you run `python -c "import clip; clip.load('ViT-B/32')"` before PyInstaller
so the model is downloaded to `~/.cache/clip` and picked up by the spec file.

**macOS "App is damaged" error:**
User needs to run: `xattr -cr /Applications/FrameWise.app`
Or you need to code-sign + notarize (requires Apple Developer account, $99/year).

**Windows SmartScreen warning:**
Expected for unsigned apps. Users click "More info → Run anyway".
Gets better with an EV Code Signing certificate (~$300/year).

---

## Roadmap

- v1.1: Drag-to-reorder manual override after AI selection
- v1.2: Video highlight detection (frame sampling)
- v1.3: Batch mode for photographers (multiple weddings)
- v2.0: Pro tier with Stripe — unlimited photos, no banner
- v2.1: Linux AppImage support

---

*Built with Electron, Flask, CLIP (OpenAI), and OpenCV.*
*Zero cloud. Zero uploads. Zero compromise on privacy.*
