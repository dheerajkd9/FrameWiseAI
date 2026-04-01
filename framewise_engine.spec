# framewise_engine.spec
# Run with: pyinstaller framewise_engine.spec
# Output: engine/dist/framewise_engine (Mac) or engine/dist/framewise_engine.exe (Win)
#
# This bundles:
#   - Python runtime
#   - Flask + CLIP + OpenCV + PyTorch (CPU)
#   - The CLIP ViT-B/32 model weights (~150MB)
#   - The static UI files (index.html)

import sys
from pathlib import Path
import torch, clip as clip_module

# Find CLIP model cache location
clip_model_path = Path(clip_module.__file__).parent

# Find OpenCV Haar cascade files
import cv2
opencv_data = Path(cv2.__file__).parent / 'data'

block_cipher = None

a = Analysis(
    ['app.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        # CLIP model weights (downloaded to torch hub cache)
        (str(Path.home() / '.cache' / 'clip'), 'clip_cache'),
        # OpenCV Haar cascades
        (str(opencv_data), 'cv2/data'),
        # Static UI files
        ('static', 'static'),
    ],
    hiddenimports=[
        'clip', 'torch', 'torchvision',
        'flask', 'flask_cors',
        'cv2', 'PIL', 'PIL.Image',
        'numpy', 'ftfy', 'regex',
        'pkg_resources.py2_stdlib',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'scipy', 'pandas'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='framewise_engine',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,         # No terminal window on Windows
    icon='../assets/icon.ico' if sys.platform == 'win32' else '../assets/icon.icns',
)

coll = COLLECT(
    exe, a.binaries, a.zipfiles, a.datas,
    strip=False, upx=True,
    upx_exclude=[],
    name='framewise_engine',
)
