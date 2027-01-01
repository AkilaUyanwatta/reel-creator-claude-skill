"""Do two exports of the same video line up? And can one's picture go with the other's sound?

compare.py <picture file> <sound file>             report only
compare.py <picture file> <sound file> --join OUT  picture of the first + sound of the second, without re-compressing either
Run as: uv run --no-project --with numpy python -I compare.py ...
"""
import argparse, json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
import numpy as np

def probe(f):
    d = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(f)], check=True, capture_output=True).stdout)
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None); a = next((s for s in d['streams'] if s['codec_type'] == 'audio'), None)
    if not v: sys.exit(f'No picture in {f}')
    mb = lambda s: int(s.get('bit_rate') or 0) / 1e6
    print(f"{Path(f).name}: {v['width']}x{v['height']} {v['codec_name']} {mb(v):.1f} Mbps, {float(d['format']['duration']):.2f}s, sound: {a['codec_name'] + f' {mb(a) * 1000:.0f} kbps' if a else 'none'}")
    return float(Fraction(v['r_frame_rate'])), float(d['format']['duration']), a and a['codec_name']

def motion(f, fps):
    """How much the picture changes at each frame. Ignores color and brightness, so different grades still match."""
    r = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-hwaccel', 'videotoolbox', '-i', str(f), '-an', '-vf', f'fps={fps}:start_time=0,scale=64:36,format=gray', '-f', 'rawvideo', '-'], check=True, capture_output=True).stdout
    x = np.frombuffer(r, np.uint8).reshape(-1, 2304).astype('f4'); x = (x - x.mean(1, keepdims=True)) / (x.std(1, keepdims=True) + 1)
    return np.concatenate([[0], np.abs(np.diff(x, axis=0)).mean(1)])

def switches(e): return [k for k in range(1, len(e)) if e[k] > .15 and e[k] > 4 * np.median(e[max(0, k - 12):k + 13])]
def pcm(f): return np.frombuffer(subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(f), '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', '-'], check=True, capture_output=True).stdout, np.int16).astype('f4')

def main():
    P = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); P.add_argument('picture'); P.add_argument('sound'); P.add_argument('--join', metavar='OUT'); a = P.parse_args()
    A, B = (Path(x).expanduser().resolve() for x in (a.picture, a.sound))
    for f in (A, B):
        if not f.is_file(): sys.exit(f'No such file: {f}')
    fps, da, aa = probe(A); _, db, ab = probe(B)
    with ThreadPoolExecutor(2) as ex: ea, eb = ex.map(lambda f: motion(f, fps), (A, B))
    sa, sb = switches(ea), switches(eb); N = 1 << (len(ea) + len(eb)).bit_length(); za, zb = ((e - e.mean()) / (e.std() + 1e-9) for e in (np.minimum(ea, 1), np.minimum(eb, 1)))
    c = np.fft.irfft(np.fft.rfft(zb, N) * np.conj(np.fft.rfft(za, N)), N); k = int(c.argmax()); k = k - N if k > N // 2 else k; like = float(c.max() / min(len(ea), len(eb)))
    lo, hi = max(0, -k), min(len(ea), len(eb) - k)  # the part both files cover
    ina, inb = [s for s in sa if lo < s < hi], [s - k for s in sb if lo < s - k < hi]; hit = lambda s, o: any(abs(s - x) <= 1 for x in o)
    onlya, onlyb = [s for s in ina if not hit(s, inb)], [s for s in inb if not hit(s, ina)]; same = len(ina) - len(onlya); t = lambda s: f'{s / fps:.2f}s'
    step = f"{abs(k)} frames ({abs(k) / fps * 1000:.0f} ms) {'later' if k > 0 else 'earlier'}" if k else 'in step'
    print(f'\nPICTURE: second file is {step}. Similarity {like:.2f}. {same} of {len(ina)} camera switches match.')
    if onlya or onlyb: print('  Edits differ near (time in the first file):', ', '.join(t(s) for s in sorted(onlya + onlyb)))
    ok = like > .5 and same >= .7 * max(1, len(ina))
    if not ok: print('  NOT THE SAME EDIT. Do not swap these files.')
    if aa and ab and ok:
        pa, pb = pcm(A), pcm(B); res = []
        for s in np.linspace(lo / fps + 3, hi / fps - 9, 8):
            x = pa[int(s * 8000):int((s + 5) * 8000)]; b0 = int((s + k / fps - 1) * 8000)
            if b0 < 0 or np.linalg.norm(x) < 1e4: continue
            y = pb[b0:b0 + len(x) + 16000]
            if len(y) < len(x) + 8000: continue
            M = 1 << (len(x) + len(y)).bit_length(); q = np.fft.irfft(np.fft.rfft(y, M) * np.conj(np.fft.rfft(x, M)), M)[:len(y) - len(x)]; j = int(q.argmax()); res.append((j / 8 - 1000, float(q[j] / np.linalg.norm(x) / (np.linalg.norm(y[j:j + len(x)]) + 1e-9))))
        if res:
            off = float(np.median([o for o, _ in res])); cor = float(np.median([r for _, r in res])); spread = max(abs(o - off) for o, r in res if r > .5) if any(r > .5 for _, r in res) else 0
            pos = f"plays {abs(off):.0f} ms {'early' if off > 0 else 'late'} compared with" if abs(off) >= 1 else 'is in step with'
            print(f"SOUND: against the picture, the first file's sound {pos} the second. Similarity {cor:.2f}: " + ('the same mix.' if cor > .97 else 'a different mix or processing.' if cor > .4 else 'NOT the same recording.') + (f' It drifts by up to {spread:.0f} ms.' if spread > 30 else ''))
            if abs(off) > 20: print('  One of them is out of step with the picture. Ask which is right, or check against a version the user has already approved.')
    if a.join:
        if not ok: sys.exit('Not joined.')
        if not ab: sys.exit('The second file has no sound.')
        o = Path(a.join).expanduser().resolve(); s = k / fps
        if o.exists(): sys.exit(f'Already exists: {o}')
        o.parent.mkdir(parents=True, exist_ok=True); shift = ['-ss', f'{s:.4f}'] if s > 0 else ['-itsoffset', f'{-s:.4f}'] if s < 0 else []
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-n', '-i', str(A), *shift, '-i', str(B), '-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', '-t', f'{da:.3f}', '-write_tmcd', '0', '-map_metadata', '-1', str(o)], check=True)
        print(f'\nJOINED: {o}')

if __name__ == "__main__": main()
