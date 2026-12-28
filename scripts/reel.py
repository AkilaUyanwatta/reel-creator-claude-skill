"""reel.py - every mechanical step of making a reel. See ../SKILL.md for the workflow.

Run as:  uv run --no-project --with pillow python -I reel.py <command> <footage folder> [...]

All files go in <footage>/reel/ (things for the user) and <footage>/reel/work/ (state, cache).
Source footage and the Resolve library are only ever read.
"""
import argparse, difflib, hashlib, json, re, sqlite3, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import quoteattr as q

VIDEO = {'.mp4', '.mov', '.mkv', '.m4v', '.avi', '.mxf', '.webm'}
AUDIO = {'.m4a', '.wav', '.mp3', '.aac', '.flac', '.ogg', '.opus', '.aif', '.aiff'}
MODEL = 'mlx-community/whisper-large-v3-turbo'
LIBRARY = Path.home() / 'Library/Application Support/Blackmagic Design/DaVinci Resolve/Resolve Project Library/Resolve Projects/Users'
PW, PH = 720, 1280  # preview size


# ---------- helpers ----------
def run(cmd, **k): return subprocess.run([str(c) for c in cmd], check=True, **k)
def ff(*a): run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *a])
def load(p): return json.loads(Path(p).read_text())
def save(p, d): Path(p).write_text(json.dumps(d, indent=1, ensure_ascii=False))

def dirs(folder):
    src = Path(folder).expanduser().resolve()
    if not src.is_dir(): sys.exit(f'No such folder: {src}')
    out = src / 'reel'; work = out / 'work'
    (work / 'seg').mkdir(parents=True, exist_ok=True)
    return src, out, work

def fresh(p):
    """Never replace something the user may already have imported or edited."""
    n, c = 2, p
    while c.exists(): c = p.with_name(f'{p.stem}_{n}{p.suffix}'); n += 1
    return c

def probe(f):
    d = json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', f], capture_output=True, text=True).stdout)
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    r = {'duration': float(d['format'].get('duration', 0)), 'created': d['format'].get('tags', {}).get('creation_time', ''),
         'audio': any(s['codec_type'] == 'audio' for s in d['streams'])}
    if v:
        w, h = v['width'], v['height']
        rot = next((abs(int(x['rotation'])) for x in v.get('side_data_list', []) if 'rotation' in x), 0)
        if rot % 180 == 90: w, h = h, w
        a, b = v['avg_frame_rate'].split('/')
        r.update(width=w, height=h, fps=round(int(a) / max(1, int(b)), 2), hdr=v.get('color_transfer') in ('arib-std-b67', 'smpte2084'))
    return r

def font(size, heavy=True):
    from PIL import ImageFont
    for p, i in (('/System/Library/Fonts/Avenir Next.ttc', 8 if heavy else 0), ('/System/Library/Fonts/Supplemental/Arial Bold.ttf', 0)):
        try: return ImageFont.truetype(p, size, index=i)
        except OSError: pass
    sys.exit('No usable font found; edit font() in reel.py')

def tc(x):
    ms = round(x * 1000)
    return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'

def write_srt(p, items):
    p.write_text('\n'.join(f'{i}\n{tc(a)} --> {tc(b)}\n{t}\n' for i, (a, b, t) in enumerate(items, 1)))

def frames_sheet(video, frames, dest, cols, width):
    sel = '+'.join(f'eq(n,{n})' for n in frames)
    ff('-i', video, '-vf', f"select='{sel}',scale={width}:-2,tile={cols}x{-(-len(frames)//cols)}:padding=4", '-fps_mode', 'vfr', '-frames:v', 1, '-update', 1, dest)


# ---------- scan ----------
def cmd_scan(a):
    """Contact sheets (2 fps, labelled) and a speech transcript, for clips not scanned before."""
    from PIL import Image, ImageDraw
    src, out, work = dirs(a.folder)
    idx_p = work / 'index.json'; idx = load(idx_p) if idx_p.exists() else {}
    files = sorted(f for f in src.iterdir() if f.suffix.lower() in VIDEO and not f.name.startswith('.'))
    new = [f for f in files if idx.get(f.name, {}).get('size') != f.stat().st_size]
    print(f'{len(files)} videos, {len(new)} new')
    others = [f.name for f in src.iterdir() if f.suffix.lower() in AUDIO | {'.txt', '.srt'}]
    if others: print('Also here:', ', '.join(others))
    if not new: return
    fr = work / 'frames'

    def grab(f):
        d = fr / f.stem; d.mkdir(parents=True, exist_ok=True)
        ff('-hwaccel', 'videotoolbox', '-i', f, '-vf', 'fps=2:round=up:start_time=0,scale=320:-2', '-q:v', 3, d / '%04d.jpg')
        return f, probe(f)
    with ThreadPoolExecutor(3) as e: info = dict(e.map(grab, new))
    for f, i in info.items(): idx[f.name] = {**i, 'size': f.stat().st_size}

    C, W, H, R = 10, 190, 356, 5
    rows = []
    for f in new:
        ims = sorted((fr / f.stem).glob('*.jpg'))
        rows += [(f.stem, r, ims[r:r + C]) for r in range(0, len(ims), C)]
    batch = len(list(work.glob('sheet_*_01.jpg'))) + 1; sheets = []
    for p in range(0, len(rows), R):
        im = Image.new('RGB', (C * W, R * H), 'white'); d = ImageDraw.Draw(im)
        for y, (n, r, fs) in enumerate(rows[p:p + R]):
            d.text((2, y * H + 1), n[-34:], fill='black')
            for x, g in enumerate(fs):
                t = Image.open(g); t.thumbnail((W - 4, H - 28)); im.paste(t, (x * W, y * H + 26))
                d.text((x * W + 2, y * H + 13), f'{(r + x) / 2:.1f}s', fill='black')
        s = work / f'sheet_{batch}_{p // R + 1:02d}.jpg'; im.save(s, quality=85); sheets.append(s)

    if not a.no_speech:
        for name, t in transcribe([f for f in new if info[f]['audio']], work).items():
            idx[name]['speech'] = [[round(s['start'], 1), round(s['end'], 1), s['text'].strip()] for s in t['segments']
                                   if s['avg_logprob'] > -1 and s['compression_ratio'] < 2.4 and s['end'] - s['start'] > .3 and len(s['text'].strip()) > 3]
    save(idx_p, idx)
    for f in new:
        i = idx[f.name]
        print(f"{f.name}  {i['duration']:.1f}s  {i['width']}x{i['height']}  {i['fps']}fps{'  HDR' if i['hdr'] else ''}  {i['created'][:16]}")
        for s in i.get('speech', []): print(f'      maybe speech {s[0]}-{s[1]}: {s[2][:160]}')
    print('\nREAD THESE SHEETS:'); [print(' ', s) for s in sheets]


# ---------- transcription (one model load for every file) ----------
def transcribe(files, work, prompt=None):
    if not files: return {}
    tools = Path(run(['uv', 'tool', 'dir'], capture_output=True, text=True).stdout.strip())
    py = tools / 'mlx-whisper/bin/python'
    if not py.exists(): sys.exit('Whisper is missing. With the user\'s OK: uv tool install mlx-whisper  (free, ~1.5 GB model on first run)')
    dest = work / 'transcripts.json'
    code = ("import sys,json,mlx_whisper\n"
            "o,m,p=sys.argv[1:4];r={}\n"
            "for f in sys.argv[4:]:\n"
            "  d=mlx_whisper.transcribe(f,path_or_hf_repo=m,condition_on_previous_text=False,word_timestamps=True,initial_prompt=p or None)\n"
            "  r[f.split('/')[-1]]=d\n"
            "json.dump(r,open(o,'w'))\n")
    run([py, '-I', '-c', code, dest, MODEL, prompt or '', *files], stdout=subprocess.DEVNULL)
    return load(dest)


# ---------- timeline rendering ----------
def frames_of(cfg):
    """[(entry, source start frame, length, timeline start frame)]"""
    F, t, r = cfg['fps'], 0, []
    for c in cfg['cuts']:
        s = round(c['in'] * F); n = round(c['out'] * F) - s
        if n < 1: sys.exit(f'Cut has no length: {c}')
        r.append((c, s, n, t)); t += n
    return r, t

def base_video(src, work, cfg):
    """Preview-size picture + original sound. Segments are cached, so re-renders are quick."""
    F = cfg['fps']; rows, total = frames_of(cfg)

    def seg(row):
        c, s, n, _ = row
        if not c.get('file'):
            key = f'gap{n}_{F}'; p = work / f'seg/{key}.mov'
            if not p.exists():
                ff('-f', 'lavfi', '-i', f'color=black:s={PW}x{PH}:r={F}', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-frames:v', n, '-t', n / F, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s16le', p)
            return p
        f = src / c['file']; key = hashlib.sha1(f"{f}{f.stat().st_size}{s}{n}{F}{PW}".encode()).hexdigest()[:16]
        p = work / f'seg/{key}.mov'
        if p.exists(): return p
        tmp = p.with_suffix('.tmp.mov'); aud = probe(f)['audio']
        ff('-hwaccel', 'videotoolbox', '-ss', f'{s / F:.4f}', '-i', f, *([] if aud else ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']),
           '-map', '0:v:0', '-map', '0:a:0' if aud else '1:a:0',
           '-vf', f'fps={F}:start_time=0,scale={PW}:{PH}:force_original_aspect_ratio=increase,crop={PW}:{PH},setsar=1,tpad=stop_mode=clone:stop=5,format=yuv420p',
           '-af', f'aresample=48000,aformat=channel_layouts=stereo,apad,atrim=end_sample={round(n * 48000 / F)}',
           '-frames:v', n, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', 15, '-c:a', 'pcm_s16le', tmp)
        tmp.rename(p); return p
    with ThreadPoolExecutor(3) as e: segs = list(e.map(seg, rows))
    lst = work / 'concat.txt'; lst.write_text(''.join(f"file 'seg/{p.name}'\n" for p in segs))
    return lst, total

def cmd_build(a):
    """cuts.json -> FCPXML timeline for Resolve, preview video and a check sheet."""
    src, out, work = dirs(a.folder); cfg = load(a.cuts or work / 'cuts.json'); F = cfg['fps']
    W, H = cfg.get('width', 1080), cfg.get('height', 1920)
    rows, total = frames_of(cfg); assets, clips, fmts = {}, [], {}
    for k, (c, s, n, t) in enumerate(rows, 1):
        f = src / c['file']
        if f.name not in assets:
            i = probe(f); wh = (i['width'], i['height']); fmts.setdefault(wh, f'f{len(fmts) + 1}')
            assets[f.name] = (f'a{len(assets) + 1}', f, int(i['duration'] * F), i, fmts[wh])
        aid, _, avail, i, fmt = assets[f.name]
        if s + n > avail: sys.exit(f"Cut {k} runs past the end of {f.name}: out={c['out']}, clip is {avail / F:.2f}s")
        fit = '' if i['height'] * W >= i['width'] * H * .95 else '<adjust-conform type="fill"/>'
        clips.append(f'<asset-clip ref="{aid}" name={q(f.name)} offset="{t}/{F}s" start="{s}/{F}s" duration="{n}/{F}s" format="{fmt}" tcFormat="NDF">{fit}'
                     f'<marker start="{s}/{F}s" duration="1/{F}s" value={q(str(k) + ". " + c.get("note", ""))}/></asset-clip>')
    ax = [f'<asset id="{i}" name={q(f.name)} start="0s" duration="{d}/{F}s" hasVideo="1" format="{fm}"' + (' hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000"' if p['audio'] else '')
          + f'><media-rep kind="original-media" src={q(f.as_uri())}/></asset>' for i, f, d, p, fm in assets.values()]
    fx = [f'<format id="{i}" name="FFVideoFormatRateUndefined" frameDuration="1/{F}s" width="{w}" height="{h}"/>' for (w, h), i in fmts.items()]
    nl = '\n'
    xml = fresh(out / f"{cfg['name']}.fcpxml")
    xml.write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9"><resources><format id="r1" name="FFVideoFormatRateUndefined" frameDuration="1/{F}s" width="{W}" height="{H}"/>
{nl.join(fx + ax)}
</resources><library><event name="Reel"><project name={q(cfg['name'])}><sequence format="r1" duration="{total}/{F}s" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k"><spine>
{nl.join(clips)}
</spine></sequence></project></event></library></fcpxml>
''')
    lst, _ = base_video(src, work, cfg); pv = fresh(out / f"{cfg['name']}_preview.mp4")
    ff('-f', 'concat', '-safe', 0, '-i', lst, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 20, '-c:a', 'aac', '-movflags', '+faststart', pv)
    frames_sheet(pv, [x for _, _, n, t in rows for x in (t + 1, t + n // 2, t + max(0, n - 2))], work / 'check.jpg', 15, 124)
    print(f'{len(rows)} cuts, {total / F:.1f}s')
    for k, (c, s, n, t) in enumerate(rows, 1): print(f"{k:3d}  {t / F:5.1f}-{(t + n) / F:5.1f}  {n / F:.1f}s  {c['file']}  {c.get('note', '')}")
    used = {c['file'] for c in cfg['cuts']}
    skipped = sorted(f.name for f in src.iterdir() if f.suffix.lower() in VIDEO and f.name not in used)
    print(f'\nNOT USED ({len(skipped)}) - tell the user:', ', '.join(skipped) or 'none')
    odd = [f'{f.name} ({p["fps"]} fps)' for _, f, _, p, _ in assets.values() if abs(p['fps'] - F) > .2]
    if odd: print('Uneven frame rate, cuts may shift slightly in Resolve:', ', '.join(odd))
    print(f'\n{xml}\n{pv}\nCHECK: {work / "check.jpg"} (first, middle, last frame of each cut)')


# ---------- read the user's edit back from Resolve ----------
def cmd_resolve(a):
    """Copy the saved Resolve project, read a timeline, write edit.json. The library is never written."""
    src, out, work = dirs(a.folder)
    dbs = sorted(LIBRARY.glob('*/Projects/**/Project.db'), key=lambda p: p.stat().st_mtime, reverse=True)
    if a.project: dbs = [p for p in dbs if p.parent.name == a.project]
    if not dbs: sys.exit('No saved Resolve project found. Ask the user to save it (Cmd+S), or to export the timeline as FCPXML.')
    import datetime
    db = dbs[0]; print(f'Project "{db.parent.name}", saved {datetime.datetime.fromtimestamp(db.stat().st_mtime):%d %b %H:%M}')
    copy = work / 'resolve_copy.db'; copy.write_bytes(db.read_bytes())
    c = sqlite3.connect(copy)
    try:
        if c.execute('pragma quick_check').fetchone()[0] != 'ok': sys.exit('The project was being saved while copied. Run this again.')
        tls = c.execute('select Name, Sequence from Sm2Timeline').fetchall()
        if a.timeline: tls = [t for t in tls if t[0] == a.timeline]
        if len(tls) != 1: sys.exit(f'Pick one with --timeline: {[t[0] for t in tls]}')
        name, seq = tls[0]
        import struct
        F = struct.unpack('<d', c.execute('select FrameRate from Sm2Sequence where Sm2Sequence_id=?', (seq,)).fetchone()[0][:8])[0]
        rows = c.execute('''select m.DbPropertyName, m.DbIndex, i.DbType, i.Name, i.Start, i.Duration, i."In", i.MediaFilePath, length(i.MediaTimemapBA), i.MediaFrameRate
            from Sm2SequenceContainer s join "Sm2SequenceContainer_Sm2TiTrack" m on m.DbOwner = s.Sm2SequenceContainer_id
            join Sm2TiItem i on i.Sm2TiTrack_id = m.DbAssociate where s.Sm2Sequence_id = ?''', (seq,)).fetchall()
    except sqlite3.Error as e:
        sys.exit(f'Resolve\'s project format looks different ({e}). Ask the user for File > Export > Timeline as FCPXML instead.')
    if abs(F - round(F)) > .001: print(f'Note: timeline runs at {F:.3f} fps; times are rounded to {round(F)} fps')
    F = round(F); num = lambda v: float(str(v or 0).split('|')[0])
    vids, voice, text, warn = [], [], [], []
    for kind, track, typ, nm, st, du, i, path, tm, mfps in rows:
        st, du, i = round(num(st)), round(num(du)), round(num(i)); suf = Path(path or '').suffix.lower()
        if kind == 'VideoTrackVec':
            if suf in VIDEO: vids.append((track, st, du, i, path))
            else: warn.append(f'{nm!r} at {st / F:.1f}s is a title, still or generator; not in my preview')
            if tm and tm > 9 and mfps and abs(struct.unpack('<d', mfps[:8])[0] - F) < .01: warn.append(f'{nm} may have a speed change; I read it as normal speed')
        elif kind == 'AudioTrackVec' and suf in AUDIO: voice.append({'file': path, 'start': st, 'in': i, 'dur': du})
        elif kind == 'SubtitleTrackVec': text.append((st, du, nm))
    # captions overlay made by this tool is not footage
    ov = [v for v in vids if 'captions' in Path(v[4]).stem.lower()]; vids = [v for v in vids if v not in ov]
    if ov: print('Styled captions overlay is on the timeline:', ', '.join(Path(v[4]).name for v in ov))
    if not vids: sys.exit('No footage on that timeline')
    zero = min(v[1] for v in vids); edges = sorted({x for v in vids for x in (v[1], v[1] + v[2])}); cuts = []
    for s, e in zip(edges, edges[1:]):  # topmost clip wins, gaps become black
        top = max((v for v in vids if v[1] <= s and v[1] + v[2] >= e), default=None, key=lambda v: v[0])
        if top is None: cuts.append({'file': None, 'in': 0, 'out': (e - s) / F, 'note': 'GAP'}); continue
        i = top[3] + s - top[1]; p = Path(top[4]); f = str(p.relative_to(src)) if p.is_relative_to(src) else str(p)
        if cuts and cuts[-1]['file'] == f and abs(cuts[-1]['out'] * F - i) < .5: cuts[-1]['out'] = (i + e - s) / F
        else: cuts.append({'file': f, 'in': i / F, 'out': (i + e - s) / F, 'note': ''})
    old = load(work / 'edit.json') if (work / 'edit.json').exists() else None
    for v in voice: v.update(start=(v['start'] - zero) / F, dur=v['dur'] / F); v['in'] /= F
    voice.sort(key=lambda v: v['start'])
    d = {'name': name, 'fps': F, 'cuts': cuts, 'voice': voice}
    save(work / 'edit.json', d); rows, total = frames_of(d)
    print(f'Timeline "{name}": {len(cuts)} cuts, {total / F:.1f}s, {len(voice)} voice clips, {len(text)} subtitles')
    for k, (x, s, n, t) in enumerate(rows, 1): print(f"{k:3d}  {t / F:5.1f}-{(t + n) / F:5.1f}  {n / F:.1f}s  {x['file'] or '--- GAP ---'}  from {x['in']:.1f}s")
    for v in voice: print(f"voice {v['start']:.2f}-{v['start'] + v['dur']:.2f}  {Path(v['file']).name}  from {v['in']:.2f}s")
    if old: print('Since last read: picture', 'unchanged' if old['cuts'] == cuts else 'CHANGED', '| voice', 'unchanged' if old['voice'] == voice else 'CHANGED')
    for w in dict.fromkeys(warn): print('Note:', w)


# ---------- voiceover hints ----------
def cmd_hints(a):
    """hints.json [{"cut": 1, "text": "...", "offset": 0}] -> SRT + silent read-along video."""
    from PIL import Image, ImageDraw
    src, out, work = dirs(a.folder); cfg = load(a.cuts or work / 'edit.json'); F = cfg['fps']
    rows, total = frames_of(cfg); hs = load(work / 'hints.json')
    at = [rows[h['cut'] - 1][3] / F + h.get('offset', 0) for h in hs]
    if at != sorted(at) or len(set(at)) != len(at): sys.exit('hints.json must be in time order')
    E = [(t, at[k + 1] if k + 1 < len(at) else total / F, h['text']) for k, (t, h) in enumerate(zip(at, hs))]
    big, small = font(44), font(25, False); inp, fc, last = [], '', '0:v'

    def wrap(d, t, f):
        L = ['']
        for w in t.split():
            z = (L[-1] + ' ' + w).strip()
            if d.textlength(z, font=f) <= 640: L[-1] = z
            else: L.append(w)
        return L
    for i, (s, e, t) in enumerate(E):
        im = Image.new('RGBA', (PW, PH), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        L = wrap(d, t, big); N = wrap(d, 'NEXT: ' + E[i + 1][2], small) if i + 1 < len(E) else []
        y = PH - 40 - (len(L) * 55 + len(N) * 33 + 44); d.rounded_rectangle((20, y, PW - 20, PH - 40), 20, fill=(0, 0, 0, 195)); y += 14
        for l in L: d.text((40, y), l, font=big, fill='white'); y += 55
        y += 6
        for l in N: d.text((40, y), l, font=small, fill=(255, 210, 80)); y += 33
        p = work / f'hint{i:02d}.png'; im.save(p); inp += ['-i', p]
        fc += f"[{last}][{i + 1}:v]overlay=enable='gte(t,{s - .001:.4f})*lt(t,{e - .001:.4f})'[o{i}];"; last = f'o{i}'
    lst, _ = base_video(src, work, cfg); ra = fresh(out / f"{cfg['name']}_ReadAlong.mp4"); srt = fresh(out / f"{cfg['name']}_Hints.srt")
    ff('-f', 'concat', '-safe', 0, '-i', lst, *inp, '-filter_complex', fc.rstrip(';'), '-map', f'[{last}]', '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 21, '-pix_fmt', 'yuv420p', '-movflags', '+faststart', ra)
    write_srt(srt, E)
    frames_sheet(ra, [round((s + e) / 2 * F) for s, e, _ in E], work / 'check_hints.jpg', 9, 250)
    for s, e, t in E:
        r = len(t.split()) / (e - s); print(f'{s:5.1f}-{e:5.1f}  {r:.1f} words/s{"  TOO FAST" if r > 3 else ""}  {t}')
    print(f'\n{ra}\n{srt}\nCHECK: {work / "check_hints.jpg"}')


# ---------- voice + captions ----------
def cmd_voice(a):
    """Rebuild the voice track as placed on the timeline and transcribe it with word timings."""
    src, out, work = dirs(a.folder); cfg = load(work / 'edit.json'); _, total = frames_of(cfg)
    if a.file: cfg['voice'] = [{'file': str(Path(a.file).expanduser().resolve()), 'start': 0, 'in': 0, 'dur': total / cfg['fps']}]; save(work / 'edit.json', cfg)
    if not cfg.get('voice'): sys.exit('No recording on the timeline. Ask the user to place it and save, or pass --file recording.m4a')
    inp, fc = [], ''
    for k, v in enumerate(cfg['voice']):
        inp += ['-i', v['file']]; ms = round(v['start'] * 1000)
        fc += f"[{k}:a:0]aresample=48000,aformat=channel_layouts=mono,atrim={v['in']:.4f}:{v['in'] + v['dur']:.4f},asetpts=PTS-STARTPTS,adelay={ms}[v{k}];"
    n = len(cfg['voice']); wav = work / 'voice.wav'
    ff(*inp, '-filter_complex', fc + ''.join(f'[v{k}]' for k in range(n)) + f'amix=inputs={n}:normalize=0:duration=longest,apad,atrim=end={total / cfg["fps"]:.4f}[o]', '-map', '[o]', '-c:a', 'pcm_s16le', wav)
    d = transcribe([wav], work, a.prompt)['voice.wav']
    words = [[w['word'].strip(), round(w['start'], 2), round(w['end'], 2), round(w['probability'], 2)] for s in d['segments'] for w in s['words']]
    save(work / 'words.json', words); print('Joins between recordings at:', [round(v['start'], 2) for v in cfg['voice'][1:]] or 'none')
    line = []
    for k, w in enumerate(words):
        line.append(f"{w[0]}@{w[1]:.2f}" + ('?' if w[3] < .5 else ''))
        if k + 1 == len(words) or words[k + 1][1] - w[2] > .35 or w[0][-1:] in '.?!': print(' '.join(line)); line = []

def caption_times(work, cfg):
    """captions.json: list of strings, or {"text","start","end"}; or {"skip":[[a,b]],"captions":[...]}."""
    F = cfg['fps']; _, total = frames_of(cfg); raw = load(work / 'captions.json')
    skip = raw.get('skip', []) if isinstance(raw, dict) else []; raw = raw['captions'] if isinstance(raw, dict) else raw
    caps = [{'text': c} if isinstance(c, str) else c for c in raw]
    norm = lambda w: re.sub(r"[^\w']", '', w.lower())
    W = [w for w in load(work / 'words.json') if not any(x <= w[1] < y for x, y in skip)]
    flat = [(k, j, norm(w)) for k, c in enumerate(caps) for j, w in enumerate(c['text'].split())]; hit = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [f[2] for f in flat], [norm(w[0]) for w in W], autojunk=False).get_opcodes():
        if tag == 'equal' or (tag == 'replace' and i2 - i1 == j2 - j1): hit.update({flat[i][:2]: W[j] for i, j in zip(range(i1, i2), range(j1, j2))})
    lost = [c['text'] for k, c in enumerate(caps) if 'start' not in c and (k, 0) not in hit and not any((k, j) in hit for j in range(len(c['text'].split())))]
    if lost: sys.exit(f'Could not find these in the recording; fix the text or give start/end: {lost}')
    res = []
    for k, c in enumerate(caps):
        ws = c['text'].split(); got = [hit.get((k, j)) for j in range(len(ws))]; known = [g for g in got if g]
        s = c.get('start', known[0][1] if known else None); e = c.get('end', known[-1][2] if known else s + 1.5)
        res.append([round(s * F), round((e + ('end' not in c) * .15) * F), ws, [round(g[1] * F) if g else None for g in got], 'end' in c])
    for k, r in enumerate(res):
        nx = res[k + 1][0] if k + 1 < len(res) else round(total)
        if r[1] > nx or (not r[4] and nx - r[1] < .3 * F): r[1] = nx  # no flicker between neighbours
        if r[1] <= r[0]: sys.exit(f'Captions out of order near: {" ".join(r[2])}')
        s, e, ws, t, _ = r; t[0] = s; t[:] = [x if x is not None and s <= x < e else None for x in t]
        for j in range(1, len(t)):
            if t[j] is None:
                m, v = next(((m, t[m]) for m in range(j + 1, len(t)) if t[m] is not None), (len(t), e)); t[j] = round(t[j - 1] + (v - t[j - 1]) / (m - j + 1))
            t[j] = max(t[j], t[j - 1] + 1)
    return res, total

def cmd_captions(a):
    """captions.json + words.json -> plain SRT, transparent styled overlay (.mov), preview."""
    from PIL import Image, ImageColor, ImageDraw, ImageFilter
    src, out, work = dirs(a.folder); cfg = load(work / 'edit.json'); F = cfg['fps']
    caps, total = caption_times(work, cfg); srt = fresh(out / f"{cfg['name']}_Captions.srt")
    write_srt(srt, [(s / F, e / F, ' '.join(w)) for s, e, w, *_ in caps])
    W, H = 1080, 440; Y0 = max(0, min(1920 - H, round(1920 * a.position) - H // 2)); hotc = ImageColor.getrgb(a.color) + (255,)
    f = font(a.size); sp = f.getlength(' '); lh = round(a.size * 1.18); wid = lambda l: f.getlength(' '.join(l))

    def lines(ws):
        if wid(ws) <= 780 or len(ws) == 1: L = [ws]
        else: L = min(([ws[:i], ws[i:]] for i in range(1, len(ws))), key=lambda p: max(map(wid, p)))
        if max(map(wid, L)) > 960: sys.exit(f'Too wide, split this caption or lower --size: {" ".join(ws)}')
        return L
    for c in caps: lines(c[2])  # fail before rendering, not halfway through

    def draw(ws, hot):
        L = lines(ws); pos = []; y = H // 2 - len(L) * lh // 2
        for l in L:
            x = (W - wid(l)) / 2
            for w in l: pos.append((x, y, w)); x += f.getlength(w) + sp
            y += lh
        sh = Image.new('L', (W, H), 0); d = ImageDraw.Draw(sh)
        for x, y, w in pos: d.text((x, y + 5), w, font=f, fill=255, stroke_width=9, stroke_fill=255)
        al = sh.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * .75)); z = Image.new('L', (W, H), 0)
        tx = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(tx)
        for k, (x, y, w) in enumerate(pos): d.text((x, y), w, font=f, fill=hotc if k == hot else (255, 255, 255, 255), stroke_width=3, stroke_fill=(20, 20, 20, 255))
        return Image.alpha_composite(Image.merge('RGBA', (z, z, z, al)), tx)

    mov = fresh(out / f"{cfg['name']}_Captions.mov"); tmp = work / 'captions.tmp.mov'
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(F), '-i', 'pipe:0', '-vf', f'pad=1080:1920:0:{Y0}:color=black@0,format=yuva444p10le',
                            '-c:v', 'prores_ks', '-profile:v', '4444', '-alpha_bits', '16', '-vendor', 'apl0', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', str(tmp)], stdin=subprocess.PIPE)
    blank = bytes(W * H * 4); cache = {}; k = 0
    for n in range(total):
        while k < len(caps) and n >= caps[k][1]: k += 1
        if k == len(caps) or n < caps[k][0]: enc.stdin.write(blank); continue
        s, _, ws, t, _ = caps[k]; hot = max(j for j, x in enumerate(t) if n >= x) if not a.no_highlight else -1
        if (k, hot) not in cache: cache[k, hot] = draw(ws, hot)
        im = cache[k, hot]
        if n - s < 4:  # quick pop-in
            z = (.86, .95, 1.03, 1.01)[n - s]; r = im.resize((round(W * z), round(H * z)), Image.LANCZOS); x, y = (W - r.width) // 2, (H - r.height) // 2
            im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); im.paste(r.crop((max(0, -x), max(0, -y), max(0, -x) + min(W, r.width), max(0, -y) + min(H, r.height))), (max(0, x), max(0, y)))
        enc.stdin.write(im.tobytes())
    enc.stdin.close()
    if enc.wait(): sys.exit('Caption render failed')
    tmp.rename(mov)
    lst, _ = base_video(src, work, cfg); pv = fresh(out / f"{cfg['name']}_Captions_preview.mp4")
    ff('-f', 'concat', '-safe', 0, '-i', lst, '-i', mov, '-i', work / 'voice.wav', '-filter_complex', f'[1:v]scale={PW}:{PH}[c];[0:v][c]overlay=format=auto[v]', '-map', '[v]', '-map', '2:a',
       '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 20, '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', pv)
    frames_sheet(pv, [(c[0] + c[1]) // 2 for c in caps], work / 'check_captions.jpg', 12, 210)
    for s, e, w, *_ in caps: print(f'{s / F:6.2f}-{e / F:6.2f}  {" ".join(w)}')
    print(f'\n{srt}\n{mov}\n{pv}\nCHECK: {work / "check_captions.jpg"}')


if __name__ == '__main__':
    P = argparse.ArgumentParser(); S = P.add_subparsers(dest='cmd', required=True)
    def add(name, fn, *opts):
        p = S.add_parser(name, help=(fn.__doc__ or '').split('\n')[0]); p.add_argument('folder'); p.set_defaults(fn=fn)
        for o, k in opts: p.add_argument(o, **k)
    add('scan', cmd_scan, ('--no-speech', {'action': 'store_true'}))
    add('build', cmd_build, ('--cuts', {}))
    add('resolve', cmd_resolve, ('--project', {}), ('--timeline', {}))
    add('hints', cmd_hints, ('--cuts', {}))
    add('voice', cmd_voice, ('--file', {}), ('--prompt', {}))
    add('captions', cmd_captions, ('--color', {'default': '#FFD640'}), ('--size', {'type': int, 'default': 76}), ('--position', {'type': float, 'default': .70}), ('--no-highlight', {'action': 'store_true'}))
    a = P.parse_args(); a.fn(a)
