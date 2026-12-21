"""导师画中画：卡通导师按旁白逐字对口型（配音的逐字时间 + 拼音定嘴型：b/p/m 闭嘴、u/o 圆嘴、a 张大；没有逐字时间就按音量开合），定时眨眼、说话时轻轻点头，叠进画面里的导师圆（默认右下角，按画面尺寸算：竖屏 1080×1920 即圆心 800, 1200、半径 120，避开平台右侧按钮）。
形象用 DiceBear 的 Micah 画风（作者 Micah Lanier，CC BY 4.0，成片要署名；scripts/形象.mjs 先画 8 张底图：嘴 4 种（闭、半张、张开、圆，半张借用张开）× 睁眼 / 闭眼），这里逐帧挑图、裁圆、叠进画面。只由时间决定画面（可复现）。
用法：python 导师.py <画面.mp4> <旁白.wav> -o <输出.mp4> [--版面 版面.json] [--位置 圆心x,圆心y,半径] [--外观 预设名 | 外观.json] [--老师 老师档案目录] [--声音 配音音色] [--逐词 timing.json]
--声音：配音用的音色（lesson.json 的 voice：edge-tts 音色名，或老师档案目录）。没给 --外观、档案里也没有外观时，按它的男女挑同性别的第一个预设；查不出男女就用女老师（和默认女声配音一致）。
--逐词：配音的逐字时间（edu-video 的 build/tts/timing.json；不给就找旁白旁边的 tts/timing.json，再配同目录的 timeline.json 定每句在哪）。找不到或和旁白对不上就按音量开合，并提醒。
--老师：老师档案目录（老师档案/<名字>/档案.json）。「数字人」里有「照片」就用老师本人的照片（scripts/真人.py，阿里云声动人像 VideoRetalk），有「外观」就画那个卡通形象。单独给的 --外观 优先。
--版面：画面交的 版面.json，用里面「数字人」的圆心、半径、底色、圈色；里面没有「数字人」（老师不要）就原样复制画面。单独给的 --位置 优先。
外观.json：{"hair": "pixie", "hairColor": "4a312c", "glasses": "round", "shirt": "collared", "shirtColor": "5199e4", "baseColor": "f9c9b6", "eyebrows": "eyelashesUp", "背景": "d9f2d0", "名字": "王老师"}
输出：叠好导师的无声画面（声音和字幕在后面的步骤加）。"""
import argparse, json, math, re, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
PRESETS = json.loads((HERE.parent / 'assets/形象预设.json').read_text(encoding='utf-8'))
ap = argparse.ArgumentParser()
ap.add_argument('video'); ap.add_argument('audio'); ap.add_argument('-o', '--out', required=True)
ap.add_argument('--外观', dest='look'); ap.add_argument('--位置', dest='pos'); ap.add_argument('--版面', dest='layout'); ap.add_argument('--老师', dest='teacher'); ap.add_argument('--逐词', dest='words'); ap.add_argument('--声音', dest='voice')
a = ap.parse_args()
NOTE = []
TD = Path(a.teacher) if a.teacher else None
if TD and not (TD / '档案.json').exists(): sys.exit(f'没找到老师档案：{TD / "档案.json"}（老师档案放在 老师档案/<名字>/档案.json）')
PROF = json.loads((TD / '档案.json').read_text(encoding='utf-8')) if TD else {}
DIG = PROF.get('数字人') or {}
PHOTO = TD / DIG['照片'] if DIG.get('照片') and not a.look else None
if PHOTO and not PHOTO.exists(): NOTE.append(f'老师档案里写的照片 {PHOTO} 不在，先用卡通形象'); PHOTO = None
def 声音性别(v):
    """配音音色是男是女：老师档案看「性别」，edge-tts 音色查它自带的音色表；查不出返回 None。"""
    if not v: return None
    f = Path(v) / '档案.json'
    if f.exists(): return json.loads(f.read_text(encoding='utf-8')).get('性别')
    try:
        import asyncio, edge_tts
        g = next((x['Gender'] for x in asyncio.run(edge_tts.list_voices()) if x['ShortName'] == v), None)
    except Exception: g = None
    return {'Female': '女', 'Male': '男'}.get(g)
SEX = None if a.look or DIG.get('外观') else PROF.get('性别') or 声音性别(a.voice)   # 没定外观：按档案或配音的男女挑同性别的第一个预设，查不出就用女老师
if not (a.look or DIG.get('外观') or SEX): NOTE.append(f'看不出配音（{a.voice or "没给"}）是男是女，先用女老师；要换就用 --外观')
a.look = a.look or DIG.get('外观') or next(k for k in PRESETS if k.startswith(SEX or '女'))
CHOSE = a.look if isinstance(a.look, str) else '档案里的外观'
if isinstance(a.look, dict): LOOK = dict(a.look); a.look = ''
elif TD and a.look not in PRESETS and (TD / a.look).exists(): a.look = str(TD / a.look)    # 档案里写的外观文件相对档案目录
if a.look:
    if a.look in PRESETS: LOOK = dict(PRESETS[a.look])
    elif Path(a.look).is_file(): LOOK = json.loads(Path(a.look).read_text(encoding='utf-8'))
    else: sys.exit(f'外观「{a.look}」既不是预设名也不是外观文件；预设有：{"、".join(PRESETS)}')
LOOK_KEYS = ['hair', 'hairColor', 'glasses', 'glassesColor', 'shirt', 'shirtColor', 'baseColor', 'facialHair', 'facialHairColor', 'eyebrows', 'earrings', '背景', '名字']
for k in [k for k in LOOK if k not in LOOK_KEYS]: NOTE.append(f'外观里的「{k}」不认识，没用上；能写的项：{"、".join(LOOK_KEYS)}'); LOOK.pop(k)
_wh = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'json', a.video], capture_output=True, check=True).stdout)['streams'][0]
VW, VH = _wh['width'], _wh['height']
LAY = {'圆心': [round(VW * 0.74), round(VH * 0.625)], '半径': round(min(VW, VH) * 0.111)}   # 默认：右下（竖屏 1080×1920 即圆心 800,1200、半径 120，避开右侧按钮列）
KEYS = ['圆心', '半径', '底色', '圈色']                          # 版面.json「数字人」能写的项（SKILL.md 同一份清单）
if a.layout:
    got = json.loads(Path(a.layout).read_text(encoding='utf-8')).get('数字人')
    if not got: shutil.copy(a.video, a.out); sys.exit(print(f'版面里没有数字人（老师不要），原样复制画面：{a.out}'))
    if isinstance(got, list) and len(got) == 3: got = {'圆心': got[:2], '半径': got[2]}     # 旧写法 [圆心x, 圆心y, 半径]
    for k in [k for k in got if k not in KEYS]: NOTE.append(f'版面「数字人」里的「{k}」数字人脚本不认识，没用上；能写的项：{"、".join(KEYS)}'); got.pop(k)
    LAY.update(got)
_cx, _cy, _r = (*map(int, a.pos.split(',')),) if a.pos else (LAY['圆心'][0], LAY['圆心'][1], LAY['半径'])
if not (_r + 20 <= _cx <= VW - _r - 20 and _r + 20 <= _cy <= VH - _r - 20):
    NOTE.append(f'数字人圆（圆心 {_cx},{_cy}，半径 {_r}，连外圈）超出画面 {VW}×{VH}，已挪回画面里')
    _r = min(_r, (min(VW, VH) - 40) // 2); _cx = min(max(_cx, _r + 20), VW - _r - 20); _cy = min(max(_cy, _r + 20), VH - _r - 20)
    a.pos = f'{_cx},{_cy},{_r}'
if LAY.get('底色') and not (a.look not in PRESETS and '背景' in LOOK): LOOK['背景'] = LAY['底色']   # 底色跟画面配色；老师自定外观里写了背景就用老师的
T = dict(zip(('cx', 'cy', 'r'), map(int, a.pos.split(',')))) if a.pos else {'cx': LAY['圆心'][0], 'cy': LAY['圆心'][1], 'r': LAY['半径']}
RING = tuple(int(LAY.get('圈色', '#FFFFFF').lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
probe = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate:format=duration', '-of', 'json', a.video], capture_output=True, check=True).stdout)
num, den = probe['streams'][0]['r_frame_rate'].split('/'); FPS = round(int(num) / int(den))
D = float(probe['format']['duration'])          # 导师跟画面一样长；旁白结束后嘴巴闭上

x0, y0 = T['cx'] - T['r'], T['cy'] - T['r']
if PHOTO:   # 老师本人：照片 + 旁白生成说话视频，按人脸取头肩一块、裁圆、叠进导师圆
    SZ = 2 * T['r']; tmp = Path(tempfile.mkdtemp(prefix='导师_')); talk_mp4 = tmp / '说话.mp4'
    _face = ['--脸', ','.join(str(v) for v in DIG['脸'])] if DIG.get('脸') else []   # 照片里脸的位置，看过照片的 agent 写进档案
    _r = subprocess.run([sys.executable, str(HERE / '真人.py'), str(PHOTO), a.audio, '-o', str(talk_mp4), '--缓存', str(TD / '.数字人缓存')] + _face, capture_output=True, text=True)
    if _r.returncode or not talk_mp4.exists():
        _why = (_r.stderr.strip().splitlines() or ['原因不明'])[-1]
        NOTE.append(f'老师照片没能生成说话视频（{_why}），这次先用卡通形象「{a.look}」；照片要正脸、清楚、只有老师一个人'); PHOTO = None
if PHOTO:
    mask = Image.new('L', (SZ * 2, SZ * 2), 0); ImageDraw.Draw(mask).ellipse([0, 0, SZ * 2 - 1, SZ * 2 - 1], fill=255); mask.resize((SZ, SZ), Image.LANCZOS).save(tmp / 'mask.png')
    ring = Image.new('RGBA', (SZ, SZ), (0, 0, 0, 0)); ImageDraw.Draw(ring).ellipse([1, 1, SZ - 2, SZ - 2], outline=RING, width=5); ring.save(tmp / 'ring.png')
    shadow = Image.new('RGBA', (SZ + 40, SZ + 40), (0, 0, 0, 0)); ImageDraw.Draw(shadow).ellipse([20, 26, SZ + 20, SZ + 26], fill=(0, 0, 0, 70))
    shadow.filter(ImageFilter.GaussianBlur(10)).save(tmp / 'shadow.png')
    crop = "crop='min(iw,ih)':'min(iw,ih)':(iw-min(iw\\,ih))/2:(ih-min(iw\\,ih))/5"
    try:    # 按人脸放大到头肩：正方形边长 = 脸高 × 2.3，脸在中间偏上（脸的位置是 真人.py 按档案里的「脸」算好的；没有就用整张）
        nx, ny, nw, nh = json.loads(Path(str(talk_mp4) + '.脸.json').read_text(encoding='utf-8'))
        w, h = map(int, subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', str(talk_mp4)],
                                       capture_output=True, text=True, check=True).stdout.strip().split(','))
        fx, fy, fw, fh = nx * w, ny * h, nw * w, nh * h; s = int(min(w, h, fh * 2.3))
        crop = f'crop={s}:{s}:{int(min(max(fx + fw / 2 - s / 2, 0), w - s))}:{int(min(max(fy + fh / 2 - s * 0.42, 0), h - s))}'
    except (FileNotFoundError, ValueError, subprocess.CalledProcessError): pass
    fc = (f"[2:v]{crop},scale={SZ}:{SZ},fps={FPS},format=rgba[f0];"
          f"[3:v]format=gray[m];[f0][m]alphamerge[f1];[f1][4:v]overlay=0:0[face];"
          f"[0:v][1:v]overlay={x0 - 20}:{y0 - 20}[s];[s][face]overlay={x0}:{y0}:shortest=1,scale=out_range=limited[v]")
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', a.video, '-i', str(tmp / 'shadow.png'), '-i', str(talk_mp4), '-loop', '1', '-i', str(tmp / 'mask.png'),
                    '-loop', '1', '-i', str(tmp / 'ring.png'), '-filter_complex', fc, '-map', '[v]', '-an', '-t', f'{D:.3f}',
                    '-c:v', 'libx264', '-crf', '16', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-color_range', 'tv', a.out], check=True)
    Path(a.out + '.json').write_text(json.dumps({'由': 'edu-avatar/导师.py', '形象': f'老师本人照片 {PHOTO.name}'}, ensure_ascii=False), encoding='utf-8')
    print(f'导师画中画：{a.out}（老师本人照片：{PHOTO.name}，{D:.1f} 秒）'); [print('提醒：' + n) for n in NOTE]; sys.exit()

# ---------- 音量包络 → 每帧嘴巴张开程度（0–1） ----------
SR = 16000
pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', a.audio, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout
x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
n = int(math.ceil(D * FPS)); hop = SR / FPS
rms = np.array([np.sqrt(np.mean(x[int(i * hop):int((i + 1) * hop)] ** 2)) if int(i * hop) < len(x) else 0 for i in range(n)])
ref = np.percentile(rms[rms > 0], 90) if (rms > 0).any() else 1
open_ = np.clip((rms / (ref + 1e-9) - 0.12) / 0.8, 0, 1)
open_ = np.convolve(open_, [0.25, 0.5, 0.25], mode='same')          # 平滑，免得嘴巴抖
talk = np.convolve((rms > ref * 0.15).astype(float), np.ones(FPS) / FPS, mode='same')   # 最近一秒在不在说话（点头用）

# ---------- 逐字口型：配音逐字时间 + 拼音 → 每帧嘴型（0 闭 / 1 半张 / 2 张开 / 3 圆） ----------
def by_pinyin():
    """返回每帧嘴型列表；用不了返回 (None, 原因)"""
    wp = Path(a.words) if a.words else Path(a.audio).parent / 'tts/timing.json'
    tp = wp.parent.parent / 'timeline.json' if a.words else Path(a.audio).parent / 'timeline.json'
    if not wp.exists() or not tp.exists(): return None, f'没找到配音的逐字时间（{wp.name} / {tp.name}）'
    try:
        from pypinyin import pinyin, Style
        tl = {l['id']: l['at'] for l in json.loads(tp.read_text(encoding='utf-8'))['lines']}
        lines = json.loads(wp.read_text(encoding='utf-8'))['lines']
    except ImportError: return None, '没装 pypinyin（pip install pypinyin）'
    except (KeyError, ValueError, TypeError) as e: return None, f'逐字时间文件读不懂（{e}）'
    V = {'a': 2, 'o': 3, 'e': 2, 'i': 1, 'u': 3, 'v': 3}
    segs = []                                                      # (起, 止, 嘴型)
    for l in lines:
        if l.get('id') not in tl: continue
        for w in l.get('words') or []:
            toks = re.findall(r'[\u4e00-\u9fff]|[A-Za-z]+', w['w'])
            for k, tok in enumerate(toks):
                d = (w['t1'] - w['t0']) / len(toks); t0 = tl[l['id']] + w['t0'] + k * d; t1 = t0 + d
                if not re.match(r'[\u4e00-\u9fff]', tok): segs.append((t0, t1, 2)); continue    # 字母按念法近似成张开
                ini = pinyin(tok, style=Style.INITIALS, strict=True)[0][0]; fin = pinyin(tok, style=Style.FINALS, strict=True)[0][0]
                if ini in ('b', 'p', 'm'):                          # 双唇音先闭一下（至少 2 帧）
                    p = min(max(2 / FPS, 0.3 * d), 0.5 * d); segs.append((t0, t0 + p, 0)); t0 += p
                if fin in ('ian', 'van', 'ie', 've'): sh = [1 if fin[0] == 'i' else 3, 2]       # 这几个韵母里的 a / e 念 ɛ
                elif fin == 'er': sh = [2]
                else:
                    sh = [V.get(c, 2) for c in (re.sub(r'(ng|n)$', '', fin) or 'e')]
                    sh = [c for j, c in enumerate(sh) if j == 0 or c != sh[j - 1]]
                wt = [1] if len(sh) == 1 else ([0.35, 0.65] if fin[0] in 'iuv' else [0.6, 0.4]) if len(sh) == 2 else [0.25, 0.5, 0.25]
                for j, c in enumerate(sh):
                    s0 = t0 + (t1 - t0) * sum(wt[:j]); segs.append((s0, s0 + (t1 - t0) * wt[j], c))
    if not segs: return None, '逐字时间里没有字'
    segs.sort(); seq = [0] * n; k = 0
    for i in range(n):
        t = i / FPS
        while k < len(segs) - 1 and segs[k][1] <= t: k += 1
        g = segs[k]
        if g[0] <= t < g[1]: seq[i] = g[2]
        elif k > 0 and segs[k - 1][1] <= t < g[0] and g[0] - segs[k - 1][1] <= 0.12: seq[i] = segs[k - 1][2]   # 字间小空隙不闭嘴
    sp = rms > ref * 0.15; op = np.array(seq) > 0             # 对得上的配音：闭嘴的帧里有声音的约一两成；张嘴的帧大多有声音
    if not op.any() or sp[op].mean() < 0.5 or sp[~op].mean() > 0.4:
        return None, '逐字时间和这段旁白对不上（可能不是同一次配音生成的）'
    return seq, ''

SHAPE, why = by_pinyin()
if SHAPE is None:
    SHAPE = [0 if o < 0.15 else 1 if o < 0.5 else 2 for o in open_]
    if not why.startswith('没找到'): NOTE.append(f'{why}，嘴巴改按音量开合')

# ---------- 底图：嘴 4 种 × 睁眼 / 闭眼 ----------
R = T['r']; SZ = 2 * R
tmp = Path(tempfile.mkdtemp(prefix='导师_'))
(tmp / 'look.json').write_text(json.dumps(LOOK, ensure_ascii=False), encoding='utf-8')
_r = subprocess.run(['node', str(HERE / '形象.mjs'), str(tmp / 'look.json'), str(tmp), str(SZ)], capture_output=True, text=True)
if _r.returncode: sys.exit(f'画卡通形象失败：{_r.stderr[-400:]}')
NOTE += [l[3:] for l in _r.stdout.splitlines() if l.startswith('提醒：')]
BASE = {(m, e): Image.open(tmp / f'm{m}_e{e}.png').convert('RGBA') for m in range(4) for e in range(2)}
bg = Image.new('RGBA', (SZ, SZ), BASE[0, 0].getpixel((2, 2)))
mask = Image.new('L', (SZ * 2, SZ * 2), 0); ImageDraw.Draw(mask).ellipse([0, 0, SZ * 2 - 1, SZ * 2 - 1], fill=255); mask = mask.resize((SZ, SZ), Image.LANCZOS)
ring = Image.new('RGBA', (SZ, SZ), (0, 0, 0, 0)); ImageDraw.Draw(ring).ellipse([1, 1, SZ - 2, SZ - 2], outline=RING, width=5)
FF = next((f for f in [HERE.parent / 'assets/fonts/NotoSansSC.ttf', Path('/System/Library/Fonts/Hiragino Sans GB.ttc')] if f.exists()), None)
NAME = str(LOOK.get('名字') or ''); font = None
if NAME and FF:      # 名牌：放得进圆里下部（圆在那儿变窄，字宽不超过直径的 45%），太长先缩字号，再不行截断
    for fs in range(round(SZ * 0.0625), round(SZ * 0.054) - 1, -1):
        font = ImageFont.truetype(str(FF), fs)
        if font.getlength(NAME) <= SZ * 0.45: break
    if font.getlength(NAME) > SZ * 0.45:
        while len(NAME) > 1 and font.getlength(NAME + '…') > SZ * 0.45: NAME = NAME[:-1]
        NOTE.append(f'名字「{LOOK["名字"]}」太长，名牌放不下，显示成「{NAME}…」；建议只写「X老师」'); NAME += '…'

def frame(m, e, dy):
    img = bg.copy(); img.alpha_composite(BASE[m, e], (0, dy))            # 点头：整个人往下挪几像素
    if NAME and font:
        d = ImageDraw.Draw(img); w = d.textlength(NAME, font=font); h = font.size + 7
        d.rounded_rectangle([SZ / 2 - w / 2 - 10, SZ * 0.84, SZ / 2 + w / 2 + 10, SZ * 0.84 + h], radius=8, fill=(255, 255, 255, 220))
        d.text((SZ / 2, SZ * 0.84 + h / 2), NAME, font=font, fill=(40, 40, 40, 255), anchor='mm')
    img.putalpha(Image.composite(img.getchannel('A'), Image.new('L', (SZ, SZ), 0), mask))
    return Image.alpha_composite(img, ring)

cache = {}
for i in range(n):
    t = i / FPS; m = SHAPE[i]
    e = int((t % 3.7) < 0.12)                                          # 约每 3.7 秒眨一次眼
    dy = round((1 - math.cos(t * 4.2)) * 1.5 * min(1, talk[i] * 1.5))  # 说话时轻轻点头（0–3 像素）
    if (m, e, dy) not in cache: cache[m, e, dy] = frame(m, e, dy)
    cache[m, e, dy].save(tmp / f'{i:05d}.png')
shadow = Image.new('RGBA', (SZ + 40, SZ + 40), (0, 0, 0, 0)); ImageDraw.Draw(shadow).ellipse([20, 26, SZ + 20, SZ + 26], fill=(0, 0, 0, 70))
shadow = shadow.filter(ImageFilter.GaussianBlur(10)); shadow.save(tmp / 'shadow.png')
x0, y0 = T['cx'] - R, T['cy'] - R
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', a.video, '-i', str(tmp / 'shadow.png'), '-framerate', str(FPS), '-i', str(tmp / '%05d.png'),
                '-filter_complex', f'[0:v][1:v]overlay={x0 - 20}:{y0 - 20}[s];[s][2:v]overlay={x0}:{y0}:shortest=1,scale=out_range=limited[v]', '-map', '[v]', '-an',
                '-c:v', 'libx264', '-crf', '16', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-color_range', 'tv', a.out], check=True)
talking = float(np.mean([m > 0 for m in SHAPE]))
Path(a.out + '.json').write_text(json.dumps({'由': 'edu-avatar/导师.py', '形象': CHOSE}, ensure_ascii=False), encoding='utf-8')   # 记下用了哪个形象，交付说明照它写
print(f'导师画中画：{a.out}（形象：{CHOSE}；{n} 帧，{len(cache)} 种不同画面，说话帧占 {talking:.0%}，口型{"按逐字时间" if not why else "按音量"}）')
for m in NOTE: print('提醒：' + m)
