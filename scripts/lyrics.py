"""Subtitle one finished video from text the user already has (song lyrics or a script).

align  <video> --lyrics lines.json   word timings, by matching the known text to the audio
render <video>                       subtitled video, transparent overlay (.mov) and .srt
carry  <reel> --words W --cuts C     bring word times from the long video into a reel cut from it
check  <video>                       is a finished video ready to post: size, frame rate, light, slow start
Run with no options for the style the user is likely to want; see --help for the rest.
"""
import argparse, json, re, subprocess, sys, unicodedata
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

WHITE = (255, 255, 255)
DIRS = {'top': ('left', 'right'), 'bottom': ('left', 'right'), 'left': ('up', 'down'), 'right': ('up', 'down')}
FRAME = 'top:left,right:down,bottom:right,left:up'  # grows out of two opposite corners into a full border


def dirs(video):
    v = Path(video).expanduser().resolve()
    if not v.is_file(): sys.exit(f'No such video: {v}')
    out = v.parent / 'reel'; work = out / 'work'; work.mkdir(parents=True, exist_ok=True)
    return v, out, work

def fresh(p):
    q, i = p, 2
    while q.exists(): q = p.with_stem(f'{p.stem}_{i}'); i += 1
    return q

def probe(v):
    d = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(v)], check=True, capture_output=True).stdout)
    s = next((s for s in d['streams'] if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')), None)
    if not s: sys.exit('No video in that file')
    a = next((s for s in d['streams'] if s['codec_type'] == 'audio'), None)
    w, h = s['width'], s['height']
    if any(abs(int(x.get('rotation', 0))) % 180 == 90 for x in s.get('side_data_list', [])): w, h = h, w
    F = Fraction(s['avg_frame_rate'] if s.get('avg_frame_rate', '0/0') != '0/0' else s['r_frame_rate'])
    return dict(w=w - w % 2, h=h - h % 2, fps=F, n=round(float(s.get('duration') or d['format']['duration']) * F), audio=a and a['codec_name'],
                ten='10' in s.get('pix_fmt', ''), hdr=s.get('color_transfer') in ('smpte2084', 'arib-std-b67'))


# ---------- check

def cmd_check(a):
    """Flag low resolution, low frame rate, dark picture or a silent start. Only reads the video."""
    v = Path(a.video).expanduser().resolve()
    if not v.is_file(): sys.exit(f'No such video: {v}')
    i = probe(v); fps = float(i['fps']); warn = []
    print(f"{i['w']}x{i['h']}, {fps:.2f} fps, {i['n'] / fps:.1f}s, sound: {i['audio'] or 'none'}")
    if min(i['w'], i['h']) < 720: warn.append('Under 720p: export larger from the original footage. Enlarging this file adds no detail.')
    if fps < 29.9: warn.append('Under 30 fps: film and export at 30 next time. Do not convert this file, repeated frames look jerky.')
    if i['hdr']: print('HDR: brightness not measured')
    else:
        r = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(v), '-an', '-vf', 'fps=2,scale=64:64,format=gray', '-f', 'rawvideo', '-'], check=True, capture_output=True).stdout
        m = sorted(sum(r[k:k + 4096]) / 4096 / 2.55 for k in range(0, len(r) - 4095, 4096)); mid = m[len(m) // 2] if m else 0
        print(f'Typical brightness: {mid:.0f}%')
        if mid < 20: warn.append('Dark picture: look at the frames. Fine if it is a mood and faces are clear, otherwise brighten it in the edit.')
    if i['audio']:
        e = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-t', '10', '-i', str(v), '-vn', '-af', 'silencedetect=-45dB:0.5', '-f', 'null', '-'], check=True, capture_output=True, text=True).stderr
        s = re.search(r'silence_start: (-?[\d.]+)', e); q = re.search(r'silence_end: ([\d.]+)', e)
        if s and float(s[1]) < .1: warn.append(f"Silent start: first sound at {float(q[1]):.1f}s." if q else 'Silent start: no sound in the first 10 seconds.')
    print(*(f'- {w}' for w in warn), sep='\n') if warn else print('Nothing to flag')


# ---------- align

def latin(w):
    w = unicodedata.normalize('NFKD', w.lower()).replace('’', "'")
    return re.sub(r"[^a-z']", '', w).strip("'")

def cmd_align(a):
    """Match known lyrics to the audio -> work/<video>.words.json"""
    v, out, work = dirs(a.video); raw = json.loads(Path(a.lyrics).read_text(encoding='utf-8')); lines = []
    for l in raw:
        l = {'text': l} if isinstance(l, str) else l; text = l['text'].split(); rom = l.get('latin', l['text']).split()
        if len(text) != len(rom): sys.exit(f'"latin" needs one word per word of "text" ({len(rom)} vs {len(text)}): {l["text"]}')
        bad = [t for t, r in zip(text, rom) if not latin(r)]
        if bad: sys.exit(f'These need a sound-alike spelling in "latin" (a-z only, numbers written out): {bad}')
        lines.append((text, [latin(r) for r in rom]))
    if not lines: sys.exit('No lyrics given')
    info = probe(v)
    if not info['audio']: sys.exit('This video has no sound to match')
    t0 = a.start; t1 = min(a.end or 1e9, info['n'] / float(info['fps']))
    if t1 - t0 > 300: sys.exit('Over 5 minutes: align it in parts with --start/--end')
    import numpy as np, torch
    from torchaudio.pipelines import MMS_FA as B
    pcm = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', str(t0), '-t', str(t1 - t0), '-i', str(v), '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], check=True, capture_output=True).stdout
    x = torch.from_numpy(np.frombuffer(pcm, dtype=np.int16).astype('float32') / 32768)[None]
    with torch.inference_mode(): em = B.get_model(with_star=True)(x)[0][0]
    r = x.shape[1] / 16000 / em.shape[0]
    # '*' matches anything, so an intro or wordless singing at the end doesn't stretch the first or last word
    spans = iter(B.get_aligner()(em, B.get_tokenizer()(['*', *(w for _, ws in lines for w in ws), '*']))[1:-1])
    caps, weak = [], []
    for text, rom in lines:
        ws = []
        for t in text:
            s = next(spans); score = sum(c.score * (c.end - c.start) for c in s) / sum(c.end - c.start for c in s)
            ws.append({'word': t, 'start': round(t0 + s[0].start * r, 2), 'end': round(t0 + s[-1].end * r, 2), 'score': round(float(score), 2)})
            if score < .5: weak.append(f'{t} @ {ws[-1]["start"]}s ({score:.2f})')
        caps.append({'start': ws[0]['start'], 'end': round(ws[-1]['end'] + .8, 2), 'words': ws})
    for c, nx in zip(caps, caps[1:] + [None]): c['end'] = min(c['end'], nx['start'] if nx else t1)
    p = work / f'{v.stem}.words.json'; part = a.start or a.end  # a part keeps what was aligned outside it
    old = [c for c in json.loads(p.read_text(encoding='utf-8')) if not t0 <= c['start'] < t1] if part and p.exists() else []
    p.write_text(json.dumps(sorted(old + caps, key=lambda c: c['start']), ensure_ascii=False, indent=1), encoding='utf-8')
    for c in caps: print(f"{c['start']:6.2f}-{c['end']:6.2f}  {' '.join(w['word'] for w in c['words'])}")
    if weak: print('\nLeast certain, ask the user to check:', '; '.join(weak))
    # sounds outside the lyrics: a wordless part, or a line the user left out
    L = B.get_labels(star=None); prev = 0; heard = []
    for i, k in enumerate(em[:, :-1].argmax(-1).tolist()):
        if k and k != prev: heard.append((t0 + i * r, L[k]))
        prev = k
    edges = [t0] + [e for c in caps for e in (c['words'][0]['start'], c['words'][-1]['end'])] + [t1]
    for s, e in zip(edges[::2], edges[1::2]):
        h = ''.join(c for t, c in heard if s + .3 < t < e - .3)
        if e - s > 4: print(f'No lyrics for {s:.1f}-{e:.1f}s' + (f', sounds like: {h}' if len(h) > 3 else '') + '. Check whether anyone sings or talks there.')
    print(f'\n{p}')


# ---------- carry

def cmd_carry(a):
    """Word times from the long video + the reel's cuts.json -> work/<reel>.words.json"""
    v, out, work = dirs(a.video); cfg = json.loads(Path(a.cuts).read_text(encoding='utf-8')); F = cfg['fps']; segs = []; t = 0
    for c in cfg['cuts']:  # neighbouring cuts that only change the crop count as one stretch
        s, e = round(c['in'] * F), round(c['out'] * F)
        if segs and segs[-1][3] == c['file'] and segs[-1][1] == s: segs[-1][1] = e
        else: segs.append([s, e, t, c['file']])
        t += e - s
    if len({c['file'] for c in cfg['cuts']}) > 1: sys.exit('These cuts use several videos; align the finished reel instead')
    if abs(t / F - probe(v)['n'] / float(probe(v)['fps'])) > .2: sys.exit(f'{v.name} is not the length of these cuts ({t / F:.2f}s). Wrong cuts file?')
    caps, clipped = [], []
    for s, e, at, _ in segs:
        s, e, at = s / F, e / F, at / F
        for c in json.loads(Path(a.words).read_text(encoding='utf-8')):
            ws = [w for w in c['words'] if w['start'] < e and w['end'] > s]
            clipped += [f"{w['word']} ({w['start']:.2f}-{w['end']:.2f}s in the long video)" for w in ws if w['start'] < s - .02 or w['end'] > e + .02]
            new = [{**w, 'start': round(max(w['start'], s) - s + at, 2), 'end': round(min(w['end'], e) - s + at, 2)} for w in ws]
            if new: caps.append({'start': new[0]['start'], 'end': round(min(c['end'] if ws[-1] is c['words'][-1] else ws[-1]['end'], e) - s + at, 2), 'words': new})
    if not caps: sys.exit('No words fall inside these cuts')
    p = work / f'{v.stem}.words.json'; p.write_text(json.dumps(caps, ensure_ascii=False, indent=1), encoding='utf-8')
    for c in caps: print(f"{c['start']:6.2f}-{c['end']:6.2f}  {' '.join(w['word'] for w in c['words'])}")
    if clipped: print('\nCUT OFF, move the cut:', '; '.join(clipped))
    print(f'\n{p}')


# ---------- render

SHAPES = {'9:16': (9, 16), '4:5': (4, 5), '1:1': (1, 1)}

def canvas(w, h, shape):
    """Size that holds the whole picture in the wanted shape, without shrinking it."""
    if not shape: return w, h
    a, b = SHAPES[shape]
    if abs(w * b - h * a) < .01 * w * b: return w, h
    return (w, round(w * b / a / 2) * 2) if w * b > h * a else (round(h * a / b / 2) * 2, h)

def base_graph(w, h, W, H, brighten, pre=''):
    """[0:v] -> [b]: brightened picture, with a blurred, darker copy of itself behind when the shape changes."""
    v = '(clip(val,minval,maxval)-minval)/(maxval-minval)'
    g = f'[0:v]{pre}crop={w}:{h}:0:0,setsar=1' + (f",lutyuv=y='minval+(maxval-minval)*({v}+{brighten}*{v}*(1-{v}))'" if brighten else '')
    if (w, h) == (W, H): return g + '[b]'
    sw, sh = W // 6 * 2, H // 6 * 2
    return g + (f',split[p][q];[q]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},gblur=sigma={sw / 22:.1f},scale={W}:{H}:flags=bicubic,setsar=1,'
                f"lutyuv=y='minval+(val-minval)*0.7',noise=c0s=3:c0f=t[bg];[bg][p]overlay={(W - w) // 2}:{(H - h) // 2}:format=auto[b]")

class Text:
    """Drawn by macOS, which joins letters correctly in every script it has a font for."""
    def __init__(s, W, size, name, sample):
        import AppKit, CoreText, Quartz
        s.A, s.T, s.Q = AppKit, CoreText, Quartz; s.W, s.size = W, size; s.BH = round(size * 4.6); s.lh = round(size * 1.3)
        name = name or ('SinhalaSangamMN-Bold' if re.search('[\u0d80-\u0dff]', sample) else 'AvenirNext-Heavy')
        s.font = AppKit.NSFont.fontWithName_size_(name, size)  # missing letters fall back to another macOS font
        if not s.font: sys.exit(f'Font not found: {name} (use its PostScript name, shown in Font Book)')
        s.sp = s.width('n n') - s.width('nn')

    def attr(s, t, sw=0):
        A = s.A; d = {A.NSFontAttributeName: s.font, A.NSForegroundColorAttributeName: A.NSColor.whiteColor()}
        if sw: d[A.NSStrokeWidthAttributeName] = 200 * sw / s.size; d[A.NSStrokeColorAttributeName] = A.NSColor.whiteColor()
        return A.NSAttributedString.alloc().initWithString_attributes_(t, d)

    def width(s, t): return s.attr(t).size().width

    def mask(s, x, y, t, sw=0):
        from PIL import Image
        Q = s.Q; c = Q.CGBitmapContextCreate(None, s.W, s.BH, 8, s.W * 4, Q.CGColorSpaceCreateDeviceRGB(), Q.kCGImageAlphaPremultipliedLast); Q.CGContextSetLineJoin(c, Q.kCGLineJoinRound)
        for k in {0, sw}: Q.CGContextSetTextPosition(c, x, s.BH - y); s.T.CTLineDraw(s.T.CTLineCreateWithAttributedString(s.attr(t, k)), c)
        return Image.frombytes('RGBA', (s.W, s.BH), bytes(Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(Q.CGBitmapContextCreateImage(c))))).getchannel('A')

    def layout(s, ws):
        """-> [(x, baseline, width, line)] per word, and whether it reads right to left"""
        W = [s.width(w) for w in ws]; wid = lambda i, j: sum(W[i:j]) + s.sp * (j - i - 1); n = len(ws); cuts = [(0, n)]
        if wid(0, n) > s.W * .84 and n > 1: k = min(range(1, n), key=lambda k: max(wid(0, k), wid(k, n))); cuts = [(0, k), (k, n)]
        if max(wid(*c) for c in cuts) > s.W * .92: sys.exit(f'Too wide, split this line or lower --size: {" ".join(ws)}')
        rtl = any(unicodedata.bidirectional(c) in ('R', 'AL') for c in ''.join(ws)); res = []
        for l, (i, j) in enumerate(cuts):
            x = (s.W - wid(i, j)) / 2; y = round(s.BH / 2 + s.size * .34 + (l - (len(cuts) - 1) / 2) * s.lh); row = []
            for k in range(i, j)[::-1 if rtl else 1]: row.append((x, y, W[k], l)); x += W[k] + s.sp
            res += row[::-1] if rtl else row
        return res, rtl

    def draw(s, ws, pos, color):
        from PIL import Image, ImageFilter
        u = s.size / 76; sh = Image.new('L', (s.W, s.BH), 0)
        for w, (x, y, *_) in zip(ws, pos): sh.paste(255, (0, 0), s.mask(x, y + 4 * u, w, 9 * u))
        im = Image.new('RGBA', (s.W, s.BH), (0, 0, 0, 0)); im.putalpha(sh.filter(ImageFilter.GaussianBlur(9 * u)).point(lambda v: min(235, int(v * 1.05))))  # strong enough for white clothes
        for w, (x, y, *_) in zip(ws, pos):
            for sw, col in ((2.6 * u, (16, 16, 16)), (0, color)):
                l = Image.new('RGBA', im.size, col + (0,)); l.putalpha(s.mask(x, y, w, sw)); im = Image.alpha_composite(im, l)
        return im


def parse_bars(spec):
    bars = {}
    for b in filter(None, (FRAME if spec == 'frame' else '' if spec == 'none' else spec).split(',')):
        side, _, way = b.strip().partition(':')
        if way not in DIRS.get(side, ()): sys.exit(f'Bad bar "{b}". Use side:direction, such as bottom:right or left:up')
        bars[side] = way
    return bars

def cmd_render(a):
    """Subtitled video in one or more shapes"""
    shapes = [s.strip() for s in a.shape.split(',')] if a.shape else [None]
    if any(s and s not in SHAPES for s in shapes): sys.exit(f'Shapes: {", ".join(SHAPES)}')
    if not 0 <= a.brighten <= 1: sys.exit('--brighten goes from 0 to 1')
    for s in shapes: render_one(a, s)

def render_one(a, shape):
    """words.json -> subtitled video, transparent overlay, .srt (or --test stills, --sample seconds)"""
    from PIL import Image, ImageColor
    v, out, work = dirs(a.video); info = probe(v); w0, h0, F, N = info['w'], info['h'], info['fps'], info['n']; fps = float(F); W, H = canvas(w0, h0, shape)
    stem = v.stem + (f"_{shape.replace(':', 'x')}" if shape else '')
    p = Path(a.words) if a.words else work / f'{v.stem}.words.json'
    if not p.exists(): sys.exit(f'Run align first: no {p}')
    caps = json.loads(p.read_text(encoding='utf-8')); hot = ImageColor.getrgb(a.color)[:3]; bars = parse_bars(a.bars)
    size = a.size or round(min(W, H) * .0734); pos_y = a.position or (.70 if H / W > 1.6 else .83); bw = a.bar_size or max(4, round(min(W, H) * .0116))
    T = Text(W, size, a.font, ' '.join(w['word'] for c in caps for w in c['words'])); Y0 = round(H * pos_y) - T.BH // 2; cache = {}
    for c, nx in zip(caps, caps[1:]):
        if nx['start'] < c['end']: c['end'] = nx['start']
    if caps[-1]['end'] > N / fps - .6: caps[-1]['end'] = N / fps + 1  # stay fully lit to the last frame, in case a player pauses there
    for c in caps:
        if c['end'] <= c['start']: sys.exit(f'Captions overlap or are out of order at {c["start"]}s')
        T.layout([w['word'] for w in c['words']])  # fail before rendering, not halfway through

    def caption(n):
        for i, c in enumerate(caps):
            s, e = round(c['start'] * fps) - 2, round(c['end'] * fps)
            if i: s = max(s, round(caps[i - 1]['end'] * fps))
            if not s <= n < e: continue
            ws = [w['word'] for w in c['words']]
            if i not in cache: pos, rtl = T.layout(ws); cache[i] = (T.draw(ws, pos, WHITE), T.draw(ws, pos, hot), pos, rtl)
            base, full, pos, rtl = cache[i]; im = base.copy(); now = (n + 1) / fps
            cur = max([k for k, w in enumerate(c['words']) if now >= w['start']], default=0)
            for k, (w, (x, y, wd, l)) in enumerate(zip(c['words'], pos)):
                if a.highlight == 'none' or (a.highlight == 'word' and k != cur) or k > cur: continue
                m = T.sp / 2; x0, x1 = max(0, int(x - m)), min(W, int(x + wd + m)); nl = pos[-1][3]
                box = (x0, 0 if l == 0 else y - round(T.lh * .68), x1, T.BH if l == nl else y + T.lh - round(T.lh * .68)); part = full.crop(box)
                if a.highlight == 'fill':
                    soft = size * .13; q = min(1, max(0, (n / fps - w['start']) / max(.04, w['end'] - w['start']))); L = x1 - x0; X = -soft + (L + 2 * soft) * q
                    row = Image.new('L', (L, 1)); row.putdata([round(255 * max(0, min(1, (X - j) / soft + .5))) for j in range(L)][::-1 if rtl else 1])
                    part = Image.composite(part, base.crop(box), row.resize(part.size))
                im.paste(part, box[:2])
            f = min(1, (n - s + 1) / 4, (e - n) / 4)
            if f < 1: im.putalpha(im.getchannel('A').point(lambda v: int(v * f)))
            return im

    def strip(L, n):
        q = (n + 1) / N; q = 1 if n >= N - 1 else {'linear': q, 'out': .2 * q + .8 * (1 - (1 - q) ** 2), 'in': .2 * q + .8 * q * q}[a.bar_ease]
        on, off = hot + (255,), (255, 255, 255, 70); x = L * q; k = int(x); f = x - k
        row = [on] * k + ([tuple(round(i * f + j * (1 - f)) for i, j in zip(on, off))] if k < L else []) + [off] * (L - k - 1)
        im = Image.new('RGBA', (L, 1)); im.putdata(row); return im.resize((L, bw), Image.NEAREST)

    R = Image.Transpose; turn = {'right': None, 'left': R.ROTATE_180, 'up': R.ROTATE_90, 'down': R.ROTATE_270}
    top, bot = bw * ('top' in bars), bw * ('bottom' in bars)
    def overlay(n):
        z = Image.new('RGBA', (W, H), (0, 0, 0, 0)); im = caption(n)
        if im: z.paste(im, (0, Y0))
        for side, way in bars.items():
            s = strip(W if side in ('top', 'bottom') else H - top - bot, n); s = s.transpose(turn[way]) if turn[way] is not None else s
            z.paste(s, {'top': (0, 0), 'bottom': (0, H - bw), 'left': (0, top), 'right': (W - bw, top)}[side])
        return z

    if a.test:
        def still(i): return subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', str(i / fps), '-i', str(v), '-filter_complex', base_graph(w0, h0, W, H, a.brighten), '-map', '[b]', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], check=True, capture_output=True).stdout
        pick = caps[::-(-len(caps) // 8)]; fr = [min(N - 2, round((c['start'] + min(c['end'], N / fps)) / 2 * fps)) for c in pick]; w = 480; h = round(H * w / W)
        with ThreadPoolExecutor(4) as ex: raw = list(ex.map(still, fr))
        S = Image.new('RGB', (4 * w, -(-len(fr) // 4) * h))
        for i, (n, b) in enumerate(zip(fr, raw)): im = Image.frombytes('RGB', (W, H), b); o = overlay(n); im.paste(o, (0, 0), o); S.paste(im.resize((w, h)), (i % 4 * w, i // 4 * h))
        q = work / f"check_lyrics{'_' + shape.replace(':', 'x') if shape else ''}.jpg"; S.save(q); return print(f'CHECK: {q}')

    lo, hi, cut = 0, N, []
    if a.sample is not None: lo = min(N - 1, round(a.sample * fps)); hi = min(N, lo + round(5 * fps)); cut = ['-ss', str(lo / fps), '-t', str((hi - lo) / fps)]
    tags = ['-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709']; made = []
    burn = not info['hdr']; mov = a.sample is None and not a.no_overlay
    if not burn: print('HDR video: only the overlay and .srt are made, because adding text here would spoil the colors. Combine them in Resolve.'); mov = True
    if not burn and a.sample is not None: sys.exit('No sample for HDR video; use --test')
    g = '[1:v]scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le' + (',split[a][m]' if burn and mov else '[a]' if burn else '[m]'); cmd = []
    if burn:
        t = fresh((work / f'{stem}_sample.mp4') if cut else (out / f'{stem}_subtitled.mp4')); made.append(t)
        f1, f2 = ('yuv420p10', 'yuv420p10le') if info['ten'] else ('yuv420', 'yuv420p')
        g += ';' + base_graph(w0, h0, W, H, a.brighten, f'fps={F},') + f';[b][a]overlay=0:0:format={f1},format={f2}[v]'
        enc = ['-c:v', 'libx265', '-x265-params', 'log-level=error', '-tag:v', 'hvc1'] if info['ten'] else ['-c:v', 'libx264']
        cmd += ['-map', '[v]', '-map', '0:a:0?', *enc, '-preset', 'fast', '-crf', '15', *tags, *(['-c:a', 'copy'] if info['audio'] == 'aac' and not cut else ['-c:a', 'aac', '-b:a', '320k']), '-movflags', '+faststart', str(t)]
    if mov:
        t = fresh(out / f'{stem}_Captions.mov'); made.append(t)
        cmd += ['-map', '[m]', '-c:v', 'prores_ks', '-profile:v', '4444', '-alpha_bits', '16', '-vendor', 'apl0', *tags, str(t)]
    enc = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', *cut, '-i', str(v), '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(F), '-i', 'pipe:0', '-filter_complex', g, *cmd], stdin=subprocess.PIPE)
    try:
        for n in range(lo, hi): enc.stdin.write(overlay(n).tobytes())
        enc.stdin.close()
    except BrokenPipeError: pass
    if enc.wait(): sys.exit('Render failed')
    if not cut:
        tc = lambda x: '%02d:%02d:%02d,%03d' % (x // 3600000, x // 60000 % 60, x // 1000 % 60, x % 1000)
        t = fresh(out / f'{stem}_Captions.srt'); made.append(t)
        t.write_text('\n'.join(f"{i}\n{tc(round(c['start'] * 1000))} --> {tc(round(min(c['end'], N / fps) * 1000))}\n{' '.join(w['word'] for w in c['words'])}\n" for i, c in enumerate(caps, 1)), encoding='utf-8')
    print(*made, sep='\n')


if __name__ == '__main__':
    P = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); S = P.add_subparsers(dest='cmd', required=True)
    p = S.add_parser('align', help=cmd_align.__doc__); p.set_defaults(fn=cmd_align); p.add_argument('video'); p.add_argument('--lyrics', required=True)
    p.add_argument('--start', type=float, default=0, help='align only this part, keeping the rest'); p.add_argument('--end', type=float)
    p = S.add_parser('carry', help=cmd_carry.__doc__); p.set_defaults(fn=cmd_carry); p.add_argument('video'); p.add_argument('--words', required=True); p.add_argument('--cuts', required=True)
    p = S.add_parser('check', help=cmd_check.__doc__); p.set_defaults(fn=cmd_check); p.add_argument('video')
    p = S.add_parser('render', help=cmd_render.__doc__); p.set_defaults(fn=cmd_render); p.add_argument('video'); p.add_argument('--words')
    p.add_argument('--highlight', choices=['word', 'fill', 'none'], default='word'); p.add_argument('--color', default='#FFD640')
    p.add_argument('--shape', help='9:16, 4:5 or 1:1, or several with commas; fills the extra space with a blurred copy'); p.add_argument('--brighten', type=float, default=0, metavar='0-1', help='0.2 is slight, 0.35 is gentle')
    p.add_argument('--size', type=int); p.add_argument('--position', type=float); p.add_argument('--font')
    p.add_argument('--bars', default='none', help=f'none, frame, or side:direction pairs such as "{FRAME}"')
    p.add_argument('--bar-ease', choices=['linear', 'out', 'in'], default='linear'); p.add_argument('--bar-size', type=int)
    p.add_argument('--test', action='store_true', help='stills only'); p.add_argument('--sample', type=float, metavar='SECOND', help='5 seconds from here'); p.add_argument('--no-overlay', action='store_true')
    a = P.parse_args(); a.fn(a)
