"""字幕压制：画面 + 声音 + 每句时间表 → 成片（并另出 .srt）。字幕时间用配音时实测的时间，不靠识别。
本机 ffmpeg 常常没有 libass / drawtext，所以每条字幕先用 Pillow 画成透明 PNG，再用 ffmpeg 的 overlay 按时间叠上去（只用最基础的滤镜，哪台机器都能跑）。
（12-01 和 libass、浏览器排版、stable-ts 横向比过：中文断行和切条这套更好，渲染效果和 libass 一样，见 项目决定.md。）

用法：python 压字幕.py <时间表.json> <画面.mp4> <声音.wav> -o <成片.mp4> [--版面 版面.json] [--逐词 timing.json]
                      [--位置 顶部y] [--左 x] [--右 x] [--对齐 居中|左|右] [--最多行数 2] [--字体 字体文件] [--字号 60]
                      [--字色 #FFFFFF] [--描边 #000000|无] [--底色 #00000099|无] [--只要srt]
  时间表.json：{"dur": 总秒数, "lines": [{"show": "屏上文字", "start": 开口秒, "end": 收口秒, "at": 这句音频放在第几秒}, ...]}（edu-video 的 build/timeline.json）
  --逐词：配音的逐词时间（edu-video 的 build/tts/timing.json；不给就找时间表旁边的 tts/timing.json）。有它时，一句拆成几条字幕按每个字真正说出的时刻分；没有就按字数分
  --版面：画面交的 版面.json 里的「字幕」（能写的项见 SKILL.md），单独给的参数优先；不认识的项、放不下的位置会在最后提醒
默认（按画面尺寸算）：字幕带顶部在画面高度 70% 处，左右各留 8%，最多 2 行，字号 = 画面宽 / 18，白字、深色细描边加淡阴影，不加底框；字体用思源黑体（字全）
输出：成片.mp4、同名 .srt；最后一行汇报用的字体样式、几句拆成几条，以及要注意的提醒"""
import argparse, difflib, json, re, subprocess, sys, tempfile
from pathlib import Path
import jieba
from PIL import Image, ImageDraw, ImageFilter, ImageFont

jieba.setLogLevel(60)

HERE = Path(__file__).resolve().parent
PUNCT = '，。！？；：、,.!?;:'
DROP = '，。；：、,.;:'   # 行尾去掉的标点；问号、感叹号留着，问句、感叹句才看得出来
KEYS = ['顶部y', '左', '右', '对齐', '最多行数', '字体', '字号', '字色', '描边', '底色']     # 版面.json「字幕」能写的项（SKILL.md 同一份清单）
FONTS = ['fonts/NotoSansSC.ttf', str(HERE.parent / 'assets/fonts/NotoSansSC.ttf'),
         '/System/Library/Fonts/Hiragino Sans GB.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 'C:/Windows/Fonts/msyh.ttc']

ap = argparse.ArgumentParser()
ap.add_argument('timeline'); ap.add_argument('video'); ap.add_argument('audio'); ap.add_argument('-o', '--out', required=True)
ap.add_argument('--版面', dest='layout'); ap.add_argument('--逐词', dest='words'); ap.add_argument('--只要srt', dest='srtonly', action='store_true')
ap.add_argument('--位置', dest='顶部y', type=int)
for k in ('左', '右', '最多行数', '字号'): ap.add_argument(f'--{k}', dest=k, type=int)
for k in ('对齐', '字体', '字色', '描边', '底色'): ap.add_argument(f'--{k}', dest=k)
a = ap.parse_args()
NOTE = []                                                   # 交给调用方的提醒

pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'json', a.video], capture_output=True, check=True).stdout)
W, H = pr['streams'][0]['width'], pr['streams'][0]['height']
ST = {'顶部y': round(H * 0.70), '左': round(W * 0.08), '右': round(W * 0.92), '对齐': '居中', '最多行数': 2, '字体': None,
      '字号': round(W / 18), '字色': '#FFFFFF', '描边': '#1A1A1A', '底色': None}
base = [Path.cwd()]; LAYOUT = {}
if a.layout:
    lp = Path(a.layout); base = [lp.parent, lp.parent.parent, Path.cwd()]
    LAYOUT = json.loads(lp.read_text(encoding='utf-8'))
    got = dict(LAYOUT.get('字幕') or {})
    if '字幕带顶部y' in LAYOUT and '顶部y' not in got: got['顶部y'] = LAYOUT['字幕带顶部y']        # 旧写法
    reg = got.pop('区域', None)
    if isinstance(reg, dict):                                # 旧写法：区域{左,右,最多行数,水平对齐}
        for k, v in reg.items():
            k2 = {'水平对齐': '对齐'}.get(k, k)
            if k2 in KEYS: got.setdefault(k2, v)
            else: NOTE.append(f'版面「字幕.区域」里的「{k}」字幕不用（字幕带高度由字号和最多行数决定）')
    for k in list(got):
        if k not in KEYS: NOTE.append(f'版面「字幕」里的「{k}」字幕脚本不认识，没用上；能写的项：{"、".join(KEYS)}'); got.pop(k)
    ST.update(got)
ST.update({k: getattr(a, k) for k in KEYS if getattr(a, k, None) is not None})
for k in ('描边', '底色'):
    if str(ST[k]).lower() in ('无', 'none', 'null', ''): ST[k] = None
ST['对齐'] = {'center': '居中', 'left': '左', 'right': '右', '左对齐': '左', '右对齐': '右', '居左': '左', '居右': '右'}.get(str(ST['对齐']), str(ST['对齐']))
if ST['对齐'] not in ('居中', '左', '右'): NOTE.append(f'对齐写的是「{ST["对齐"]}」，只认 居中 / 左 / 右，按居中排'); ST['对齐'] = '居中'
SZ, ML = int(ST['字号']), max(1, int(ST['最多行数'])); LH = SZ + 20
L0, R0 = max(0, int(ST['左'])), min(W, int(ST['右']))
if R0 - L0 < SZ * 6: NOTE.append(f'字幕区域只有 {R0 - L0} px 宽（不到 6 个字），已放宽到画面左右各留 8%'); L0, R0 = round(W * 0.08), round(W * 0.92)
N = max(4, (R0 - L0) / SZ)                                    # 每行最多几个字宽
band = (int(ST['顶部y']), int(ST['顶部y']) + ML * LH + 20)
if band[1] > H: NOTE.append(f'字幕带（{band[0]}–{band[1]}）超出画面底边 {H}，已上移'); band = (H - (band[1] - band[0]), H)
c = (LAYOUT.get('数字人') or {}) if isinstance(LAYOUT.get('数字人'), dict) else {}
if c.get('圆心') and c.get('半径'):                            # 和数字人圆重叠就提醒（不自己挪，位置由画面定）
    cx, cy, r = c['圆心'][0], c['圆心'][1], c['半径']
    if L0 - r < cx < R0 + r and band[0] - r < cy < band[1] + r:
        NOTE.append(f'字幕带（x {L0}–{R0}，y {band[0]}–{band[1]}）和数字人圆（圆心 {cx},{cy}，半径 {r}）可能重叠；要避开就在版面里收窄字幕的「左」「右」或挪开数字人')

FONT_DIRS = [d for d in (HERE.parent.parent / 'edu-video/assets', HERE.parent.parent.parent / '中层/edu-video/assets') if d.exists()]   # 版面.json 里的 fonts/<文件> 不在任务目录时，到画面 skill 的字体库找
def find(p):
    if not p: return None
    return next((str(b / p) for b in base + FONT_DIRS if (b / p).exists()), p if Path(p).exists() else None)
font_path = find(ST['字体']) or next((find(f) for f in FONTS if find(f)), None)
if ST['字体'] and not find(ST['字体']): NOTE.append(f'找不到字体「{ST["字体"]}」，改用 {Path(font_path).name if font_path else "（无）"}')
if not font_path: sys.exit('找不到中文字体：用 --字体 指定一个 .ttf/.ttc')
BACKS = [find('fonts/NotoSansSC.ttf'), FONTS[1], find('fonts/Inter.ttf'),            # 主字体缺的字依次到这些字体里找：Inter 有音标等拉丁扩展
         '/System/Library/Fonts/Supplemental/Arial Unicode.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'C:/Windows/Fonts/seguisym.ttf', 'C:/Windows/Fonts/segoeui.ttf']
back_paths = list(dict.fromkeys(p for p in BACKS if p and Path(p).exists() and p != font_path))
def load(path):
    f = ImageFont.truetype(path, SZ)
    try: f.set_variation_by_axes([700])            # 可变字体（如思源黑体）默认可能是最细一档，字幕用粗体
    except Exception: pass
    return f
font, backs = load(font_path), [load(p) for p in back_paths]
_tofu, _has = {}, {}
def has(f, ch):
    """这个字体里有没有这个字（和「缺字方框」比画出来的样子）"""
    if ch.isspace(): return True
    if (id(f), ch) not in _has:
        pic = lambda x: (lambda im: (ImageDraw.Draw(im).text((4, 4), x, font=f, fill=255), im.tobytes())[1])(Image.new('L', (SZ * 2, SZ * 2)))
        if id(f) not in _tofu: _tofu[id(f)] = pic('\U0010FFFD')
        _has[id(f), ch] = pic(ch) != _tofu[id(f)]
    return _has[id(f), ch]

def wlen(t):
    """按显示宽度算字数：汉字算 1，字母、数字、空格、符号约算半个"""
    return sum(1 if ord(ch) > 0x2E80 else 0.55 for ch in t)

def keep(t):
    """不能断开的位置：一串连着的英文、数字、符号中间（如 9.8、N/kg、y=kx+b，和 Unicode 断行规则一样不在里面断）、括号里面（如坐标 (0, b)）"""
    no, depth = set(), 0
    for k, ch in enumerate(t):
        if depth or (k and ord(t[k - 1]) < 0x2E80 and ord(ch) < 0x2E80 and not t[k - 1].isspace() and not ch.isspace()): no.add(k)
        depth += ch in '(（[【'; depth -= ch in ')）]】' and depth > 0
    return no

def clauses(t):
    """在标点后切成小句；括号里的标点、数字中间的小数点和逗号（2.5、1,000）不切"""
    out, cur, no = [], '', keep(t)
    for k, ch in enumerate(t):
        cur += ch
        if ch == '\n': out.append(cur); cur = ''; continue      # 台词里手动换的行：在这里断开
        nxt = t[k + 1] if k + 1 < len(t) else ''
        if ch in PUNCT and k + 1 not in no and nxt not in PUNCT and not (ch in '.,:' and t[k - 1:k].isdigit() and nxt.isdigit()):
            out.append(cur); cur = ''
    return out + ([cur] if cur.strip() else [])

TAIL = '的地得了着过過吗嗎呢吧啊呀嘛啦喇嘅咗㗎架噃囉啫'   # 跟在前一个字后面的助词，不放在行首
def 词中间(t, words=()):
    """断在这里会把一个中文词切开的位置：分词工具认出的词，加上配音自己分的词（两边各有认不出的，合起来用）"""
    no = {k for k in range(1, len(t)) if t[k] in TAIL}
    spans, pos = [], 0
    for w in jieba.cut(t): spans.append((pos, len(w))); pos += len(w)
    pos = 0
    for w in words:                                   # 配音分的词按先后在屏上文字里找；对不上的（如 150 念成一百五十）跳过
        i = t.find(w, pos)
        if i >= 0: spans.append((i, len(w))); pos = i + len(w)
    for i, n in spans:
        if re.fullmatch(r'[\u3400-\u9fff]+', t[i:i + n]): no.update(range(i + 1, i + n))
    return no

def pieces(p, words=()):
    """没有标点又超过一行的小句：切成几段差不多长的，不切开字母数字、括号和词；实在没有别的地方可断才切词"""
    out = []
    while wlen(p) > N:
        hard = keep(p); soft = hard | 词中间(p, words)
        n = -(-wlen(p) // N); c = len(p) / n
        fit = [k for k in range(1, len(p)) if wlen(p[:k]) <= N]
        ok = [k for k in fit if k not in soft] or [k for k in fit if k not in hard] or [max(1, round(c))]
        ok = [k for k in ok if wlen(p[k:]) <= N * (n - 1)] or ok   # 不多占行的优先
        k = min(ok, key=lambda k: abs(k - c) + 1.5 * (p[k - 1:k + 1] in jieba.dt.FREQ))   # 断口两边的字合起来也是个词的（更｜多），附近有别的断点就让开
        out.append(p[:k]); p = p[k:]
    return out + [p]

def cards(t, words=()):
    """一句话 → 几条字幕（每条最多 ML 行）：按标点切成小句，装成每行不超过 N 字宽的行，断行尽量落在标点上。返回 [(行列表, 这条在原句里的起止下标)]"""
    parts, pos = [], 0
    for c in clauses(t.strip()):
        for x in pieces(c.strip(), words):
            if x: i = t.find(x, pos); parts.append([x, i, False]); pos = i + len(x)
        if c.endswith('\n') and parts: parts[-1][2] = True
    lines, s0, end = [], None, 0      # 一行取原句里从 s0 到 end 的原文，小句之间的空格（英文）照留
    for p, i, brk in parts:
        if s0 is not None and wlen(t[s0:i + len(p)]) > N: lines.append((t[s0:end], s0)); s0 = None
        if s0 is None: s0 = i
        end = i + len(p)
        if brk: lines.append((t[s0:end], s0)); s0 = None
    if s0 is not None: lines.append((t[s0:end], s0))
    out = []
    for k in range(0, len(lines), ML):
        grp = lines[k:k + ML]; i0 = grp[0][1]; i1 = grp[-1][1] + len(grp[-1][0])
        out.append(([l.strip().rstrip(DROP + ' ') for l, _ in grp if l.strip().rstrip(PUNCT + ' ')], i0, i1))
    return out

def segs(line):
    """按字体切段：主字体缺的字依次换后备字体（都没有就还用主字体）"""
    out = []
    for ch in line:
        f = font if has(font, ch) else next((b for b in backs if has(b, ch)), font)
        if out and out[-1][1] is f: out[-1][0] += ch
        else: out.append([ch, f])
    return out

rgba = lambda h: tuple(int(h.lstrip('#')[i:i + 2], 16) for i in range(0, len(h.lstrip('#')), 2)) + ((255,) if len(h.lstrip('#')) == 6 else ())
def draw(lines, f):
    img = Image.new('RGBA', (W, band[1] - band[0]), (0, 0, 0, 0))
    txt = Image.new('RGBA', img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(txt)
    y0 = 10; sw = max(2, SZ // 20) if ST['描边'] else 0
    rows = [(segs(line), sum(d.textlength(t, font=ff) for t, ff in segs(line))) for line in lines]
    xs = [L0 if ST['对齐'] == '左' else (R0 - w if ST['对齐'] == '右' else (L0 + R0 - w) / 2) for _, w in rows]
    if ST['底色']:                                      # 有底色：几行合成一张圆角卡片
        x1, x2 = min(xs), max(x + w for x, (_, w) in zip(xs, rows))
        ImageDraw.Draw(img).rounded_rectangle([max(0, x1 - 28), y0 - 10, min(W, x2 + 28), y0 + LH * len(rows) + 2], radius=20, fill=rgba(ST['底色']))
    for k, ((ss, w), x) in enumerate(zip(rows, xs)):
        y = y0 + k * LH
        for t, ff in ss:
            d.text((x, y), t, font=ff, fill=rgba(ST['字色']), **(dict(stroke_width=sw, stroke_fill=rgba(ST['描边'])) if sw else {})); x += d.textlength(t, font=ff)
    if not ST['底色']:                                  # 没有底框时加一层淡阴影，浅色画面上也看得清
        sh = Image.new('RGBA', img.size, (0, 0, 0, 0)); sh.putalpha(txt.getchannel('A').point(lambda v: v * 0.55))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)), (0, 4))
    img.alpha_composite(txt); img.save(f)

# ---------- 每个字什么时候说出来（有逐词时间时） ----------
TLp = Path(a.timeline); TL = json.loads(TLp.read_text(encoding='utf-8'))
L = [x for x in TL['lines'] if x.get('start') is not None]; D = TL['dur']
wp = Path(a.words) if a.words else TLp.parent / 'tts/timing.json'
WORDS = {l['id']: l for l in json.loads(wp.read_text(encoding='utf-8'))['lines']} if wp.exists() else {}
def char_times(s):
    """屏上文字每个字说出的时刻（秒）；和配音文字不同的地方（如 150 对「一百五十」）用前后对上的字插值。没有逐词时间返回 None"""
    w = WORDS.get(s.get('id'), {}).get('words') if s.get('at') is not None else None
    if not w: return None
    say, ts_ = '', []
    for x in w:
        n = len(x['w']) or 1
        for k, ch in enumerate(x['w']): say += ch; ts_.append(s['at'] + x['t0'] + (x['t1'] - x['t0']) * k / n)
    show = s.get('show') or ''; t = [None] * len(show)
    for i, j, n in difflib.SequenceMatcher(None, say.lower(), show.lower(), autojunk=False).get_matching_blocks():
        for k in range(n): t[j + k] = ts_[i + k]
    known = [k for k, v in enumerate(t) if v is not None]
    for k in range(len(show)):
        if t[k] is None:
            p = max([q for q in known if q < k], default=None); q = min([q for q in known if q > k], default=None)
            t0 = t[p] if p is not None else s['start']; t1 = t[q] if q is not None else s['end']
            t[k] = t0 + (t1 - t0) * (k - (p if p is not None else -1)) / ((q if q is not None else len(show)) - (p if p is not None else -1))
    for k in range(1, len(t)): t[k] = max(t[k], t[k - 1])
    return t

def ts(t):
    t = max(0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f'{h:02d}:{m:02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}'.replace(',1000', ',999')

subs, used_words = [], 0
for i, s in enumerate(L):
    nxt = L[i + 1]['start'] if i + 1 < len(L) else None
    st, en = max(0, s['start'] - 0.05), min(D, s['end'] + 0.6, nxt - 0.05 if nxt is not None else D)   # 停顿久了字幕先撤，不挂到下一句
    show = s.get('show') or s.get('say') or ''; cs = cards(show, [w['w'] for w in WORDS.get(s.get('id'), {}).get('words') or []]); ct = char_times(s) if len(cs) > 1 else None
    used_words += bool(ct)
    tot = sum(len(''.join(c)) for c, _, _ in cs) or 1; acc = 0
    for k, (c, i0, i1) in enumerate(cs):            # 拆成几条：有逐词时间按每条第一个字说出的时刻切，没有就按字数分
        if ct: c0 = st if k == 0 else ct[i0] - 0.05
        else: c0 = st if k == 0 else s['start'] + (s['end'] - s['start']) * acc / tot
        acc += len(''.join(c))
        if ct: c1 = en if k == len(cs) - 1 else ct[cs[k + 1][1]] - 0.05
        else: c1 = en if k == len(cs) - 1 else s['start'] + (s['end'] - s['start']) * acc / tot
        subs.append({'起': round(c0, 3), '止': round(c1, 3), '行': c})
for k, x in enumerate(subs):                        # 每条至少显示 5/6 秒（Netflix 字幕规范）：往后借空档；空档不够，下一条最多晚出 0.3 秒
    if x['止'] - x['起'] < 0.83:
        want = min(x['起'] + 0.84, D)
        if k + 1 < len(subs) and want > subs[k + 1]['起'] - 0.05:
            nxt = subs[k + 1]; push = min(want + 0.05 - nxt['起'], 0.3, max(0, nxt['止'] - nxt['起'] - 0.83))
            nxt['起'] = round(nxt['起'] + push, 3); want = min(want, nxt['起'] - 0.05)
        x['止'] = round(max(x['止'], want), 3)
out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
out.with_suffix('.srt').write_text('\n'.join(f'{k + 1}\n{ts(x["起"])} --> {ts(x["止"])}\n' + '\n'.join(x['行']) + '\n' for k, x in enumerate(subs)), encoding='utf-8')

tmp = Path(tempfile.mkdtemp(prefix='压字幕_'))
args = ['ffmpeg', '-v', 'error', '-y', '-i', a.video, '-i', a.audio]
chain, prev = [], '0:v'
if not a.srtonly:
    for k, x in enumerate(subs):
        f = tmp / f'{k:03d}.png'; draw(x['行'], f); args += ['-i', str(f)]
        nm = f'v{k}'; chain.append(f"[{prev}][{k + 2}:v]overlay=0:{band[0]}:enable='between(t,{x['起']},{x['止']})'[{nm}]"); prev = nm
chain.append(f'[{prev}]scale=out_range=limited[vout]')     # 输出标准色彩范围（edu-video 截出的画面是全范围）
args += ['-filter_complex', ';'.join(chain), '-map', '[vout]', '-map', '1:a', '-c:v', 'libx264', '-crf', '18', '-preset', 'medium',
         '-pix_fmt', 'yuv420p', '-color_range', 'tv', '-c:a', 'aac', '-b:a', '160k', '-shortest', str(out)]
subprocess.run(args, check=True)
if not a.srtonly: Path(str(out) + '.json').write_text(json.dumps({'由': 'edu-subtitle/压字幕.py'}, ensure_ascii=False), encoding='utf-8')   # 交付前的检查靠它认出是本 skill 压的成片
print(f'成片：{out}（{W}×{H}，字体 {Path(font_path).name}、{SZ} 号、{ST["对齐"]}，字幕区 x {L0}–{R0}、y {band[0]} 起、最多 {ML} 行；'
      f'{len(L)} 句 → {len(subs)} 条字幕，拆开的句子{"按逐词时间分" if used_words else "按字数分时间"}；{"烧进画面" if not a.srtonly else "只出 srt"}，{D:.1f} 秒）；另出 {out.with_suffix(".srt").name}')
for n in NOTE: print('提醒：' + n)
