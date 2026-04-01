"""
FrameWise Desktop — AI Engine
Flask + CLIP + OpenCV running locally on the user's machine.
Launched by Electron, serves the UI on localhost:{port}.
No internet required. Photos never leave the device.
"""

import os
import io
import sys
import uuid
import time
import shutil
import zipfile
import argparse
import threading
import logging
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
import torch
import clip

from flask import Flask, request, jsonify, send_file, send_from_directory
from flask_cors import CORS

# ── Args ──────────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument('--port', type=int, default=47821)
args = parser.parse_args()
PORT = args.port

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('framewise')

# ── Paths ─────────────────────────────────────────────────────────────────────
# When bundled with PyInstaller, use sys._MEIPASS for bundled files
BASE    = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
STATIC  = BASE / 'static'

# Working dirs in user's temp/home
WORK_DIR  = Path.home() / '.framewise' / 'work'
OUT_DIR   = Path.home() / '.framewise' / 'output'
for d in (WORK_DIR, OUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

# ── CLIP ──────────────────────────────────────────────────────────────────────
DEVICE = 'cuda' if torch.cuda.is_available() else 'cpu'

# Apple Silicon: use MPS for ~4x speedup
if hasattr(torch.backends, 'mps') and torch.backends.mps.is_available():
    DEVICE = 'mps'

log.info(f'Loading CLIP on {DEVICE}...')
MODEL, PREPROCESS = clip.load('ViT-B/32', device=DEVICE)
MODEL.eval()
log.info('CLIP ready ✓')

# ── App ───────────────────────────────────────────────────────────────────────
app = Flask(__name__, static_folder=str(STATIC), static_url_path='')
CORS(app)

# Job store
jobs: dict = {}

# ── CLIP prompts ──────────────────────────────────────────────────────────────
ALBUM_PROMPTS = {
    'bestof': [
        'a perfect wedding photo with sharp focus, beautiful lighting, and genuine emotion',
        'bride and groom sharing a romantic emotional moment',
        'a professional quality wedding portrait with excellent composition',
        'guests celebrating with genuine joy at a wedding',
    ],
    'candid': [
        'a candid unposed spontaneous moment at a wedding',
        'people laughing naturally and genuinely at a celebration',
        'a behind the scenes unscripted wedding moment',
        'guests interacting naturally without noticing the camera',
    ],
    'decor': [
        'beautiful wedding flowers and floral arrangements',
        'elegant wedding table setting and venue decoration',
        'intricate henna mehndi design detail close up shot',
        'wedding jewellery and bridal accessories detail photography',
    ],
    'gems': [
        'a funny unexpected background moment at a wedding',
        'a sweet surprising candid moment most people would miss',
        'an elderly family member having a joyful emotional moment',
        'a child doing something cute or funny at a wedding',
    ],
}

NEG_PROMPTS = [
    'a blurry out of focus photograph',
    'a very dark underexposed photo',
    'a near duplicate burst shot of the same moment',
    'an empty room with no people',
]

# ── OpenCV helpers ────────────────────────────────────────────────────────────
def cv_score(image_bytes: bytes) -> dict:
    arr  = np.frombuffer(image_bytes, np.uint8)
    bgr  = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        return {'sharp': 0, 'bright': 0, 'face_boost': 0, 'faces': 0}

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    # Sharpness
    sharp = min(100.0, cv2.Laplacian(gray, cv2.CV_64F).var() / 5.0)

    # Brightness
    m = gray.mean()
    if m < 40:   bright = m / 40 * 50
    elif m > 220: bright = max(0, 50 - (m - 220) / 35 * 50)
    else:         bright = 70 + (m - 40) / 180 * 30

    # Faces
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
    faces   = cascade.detectMultiScale(gray, 1.1, 4, minSize=(30,30))
    fc      = len(faces)
    boost   = 15 if fc in (1,2) else 10 if fc <= 6 else 5 if fc > 0 else 0

    return {'sharp': sharp, 'bright': bright, 'face_boost': boost, 'faces': fc}


def clip_score(pil: Image.Image, custom_pos='', custom_neg='') -> dict:
    scores = {}
    for album, pos_texts in ALBUM_PROMPTS.items():
        texts = pos_texts.copy()
        if custom_pos:
            for line in custom_pos.strip().split('\n'):
                if line.strip(): texts.append(line.strip())

        neg = NEG_PROMPTS.copy()
        if custom_neg:
            for line in custom_neg.strip().split('\n'):
                if line.strip(): neg.append(line.strip())

        all_texts   = texts + neg
        tokens      = clip.tokenize(all_texts, truncate=True).to(DEVICE)
        img_tensor  = PREPROCESS(pil).unsqueeze(0).to(DEVICE)

        with torch.no_grad():
            if = MODEL.encode_image(img_tensor)
            tf = MODEL.encode_text(tokens)
            if = if / if.norm(dim=-1, keepdim=True)
            tf = tf / tf.norm(dim=-1, keepdim=True)
            sims = (if @ tf.T).squeeze(0).cpu().numpy()

        pos_sim = float(sims[:len(texts)].mean())
        neg_sim = float(sims[len(texts):].mean())
        scores[album] = max(0.0, min(100.0, (pos_sim - neg_sim + 1) / 2 * 100))

    return scores


def score_photo(image_bytes: bytes, custom_pos='', custom_neg='') -> dict:
    cv = cv_score(image_bytes)
    if cv['sharp'] < 8:
        return {**{k: 0 for k in ('bestof','candid','decor','gems')}, 'faces': cv['faces'], 'rejected': True}

    pil = Image.open(io.BytesIO(image_bytes)).convert('RGB')
    pil.thumbnail((512, 512), Image.LANCZOS)
    cl  = clip_score(pil, custom_pos, custom_neg)

    def combine(s):
        return min(100.0, s * 0.70 + cv['sharp'] * 0.20 + cv['bright'] * 0.10 + cv['face_boost'])

    return {
        'bestof': combine(cl['bestof']),
        'candid': combine(cl['candid']),
        'decor':  combine(cl['decor']),
        'gems':   combine(cl['gems']),
        'faces':  cv['faces'], 'rejected': False,
    }

# ── Background job ────────────────────────────────────────────────────────────
def run_job(job_id, file_paths, albums, custom_pos, custom_neg,
            candid_themes, quotas, output_dir):
    job = jobs[job_id]
    job['status'] = 'processing'
    scored = []

    for i, fp in enumerate(file_paths):
        try:
            result = score_photo(fp.read_bytes(), custom_pos + '\n' + candid_themes, custom_neg)
            result['path'] = fp
            result['name'] = fp.name
            scored.append(result)
        except Exception as e:
            log.warning(f'Failed {fp.name}: {e}')
            scored.append({'path': fp, 'name': fp.name,
                           'bestof':0,'candid':0,'decor':0,'gems':0,'rejected':True})
        job['progress'] = int((i+1) / len(file_paths) * 80)

    job['status'] = 'building'

    # Build output folder
    out = Path(output_dir) / f'FrameWise_Albums_{job_id[:8]}'
    out.mkdir(parents=True, exist_ok=True)

    album_labels = {
        'bestof': '💍 Best Of',
        'candid': '🤣 Candid Moments',
        'decor':  '✨ Decor and Details',
        'gems':   '🎲 Hidden Gems',
    }

    counts = {}
    for key in albums:
        label = album_labels.get(key, key)
        quota = quotas.get(key, 30)
        top   = sorted([s for s in scored if not s.get('rejected')],
                       key=lambda x: x[key], reverse=True)[:quota]
        folder = out / label
        folder.mkdir(exist_ok=True)
        for item in top:
            try:
                shutil.copy2(item['path'], folder / item['name'])
            except Exception: pass
        counts[key] = len(top)
        log.info(f"Album '{label}': {len(top)} photos")

    # Also zip it
    zip_path = out.parent / f'{out.name}.zip'
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for f in out.rglob('*'):
            if f.is_file():
                zf.write(f, f.relative_to(out.parent))

    job.update({
        'status':     'done',
        'progress':   100,
        'output_dir': str(out),
        'zip_path':   str(zip_path),
        'total':      len(file_paths),
        'scored':     len([s for s in scored if not s.get('rejected')]),
        'counts':     counts,
    })

    # Cleanup uploads after 30 min
    def cleanup():
        time.sleep(1800)
        shutil.rmtree(WORK_DIR / job_id, ignore_errors=True)
    threading.Thread(target=cleanup, daemon=True).start()

# ── Routes ────────────────────────────────────────────────────────────────────
@app.route('/')
def index():
    return send_from_directory(str(STATIC), 'index.html')

@app.route('/api/health')
def health():
    return jsonify({'status': 'ok', 'device': DEVICE, 'clip': True})

@app.route('/api/process', methods=['POST'])
def process():
    files         = request.files.getlist('files')
    albums        = request.form.get('albums', 'bestof,candid,decor,gems').split(',')
    custom_pos    = request.form.get('custom_positive', '')
    custom_neg    = request.form.get('custom_negative', '')
    candid_themes = request.form.get('candid_themes', '')
    output_dir    = request.form.get('output_dir', str(Path.home() / 'Desktop'))
    quotas = {
        'bestof': int(request.form.get('quota_bestof', 40)),
        'candid': int(request.form.get('quota_candid', 30)),
        'decor':  int(request.form.get('quota_decor',  20)),
        'gems':   int(request.form.get('quota_gems',   15)),
    }

    if not files:
        return jsonify({'error': 'No files'}), 400
    if len(files) > 600:
        return jsonify({'error': 'Max 600 photos per batch'}), 400

    job_id  = str(uuid.uuid4())
    job_dir = WORK_DIR / job_id
    job_dir.mkdir()

    saved = []
    for f in files:
        if f.content_type and f.content_type.startswith('image/'):
            dest = job_dir / f.filename
            f.save(str(dest))
            saved.append(dest)

    if not saved:
        return jsonify({'error': 'No valid images'}), 400

    jobs[job_id] = {'status': 'queued', 'progress': 0, 'total': len(saved)}

    t = threading.Thread(
        target=run_job,
        args=(job_id, saved, albums, custom_pos, custom_neg,
              candid_themes, quotas, output_dir),
        daemon=True
    )
    t.start()

    return jsonify({'job_id': job_id, 'total': len(saved)})

@app.route('/api/status/<job_id>')
def status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({'error': 'Not found'}), 404
    return jsonify(job)

@app.route('/api/open-output/<job_id>')
def open_output(job_id):
    """Signal Electron to open the output folder."""
    job = jobs.get(job_id)
    if job and job.get('output_dir'):
        return jsonify({'path': job['output_dir']})
    return jsonify({'error': 'Not ready'}), 400

@app.route('/api/download/<job_id>')
def download(job_id):
    job = jobs.get(job_id)
    if not job or job['status'] != 'done':
        return jsonify({'error': 'Not ready'}), 400
    zip_path = job.get('zip_path')
    if not zip_path or not Path(zip_path).exists():
        return jsonify({'error': 'File missing'}), 404
    return send_file(zip_path, as_attachment=True,
                     download_name='FrameWise_Albums.zip')

if __name__ == '__main__':
    log.info(f'FrameWise engine starting on port {PORT}')
    app.run(host='127.0.0.1', port=PORT, threaded=True, debug=False)
