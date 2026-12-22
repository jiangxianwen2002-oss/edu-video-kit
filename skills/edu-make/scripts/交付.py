"""交付：把一次出片的结果整理成给老师的交付包。只读产物、按固定规则核对，不经过模型。

用法：python 交付.py <输出目录> [--课题 "老师的原话"]
输出目录里的 制作过程/（旧的出片没有这一层，就直接在输出目录里）应有：每个平台一个 3_<平台>/（out/成片.mp4、out/封面.png、发布.json、
核对/出处表.md、build/tts/timing.json、build/timeline.json）。
得到 交付/<平台>/ 里老师要用的四样：成片.mp4、封面.png、发布文案.md（标题、封面字、话题、简介）、出处表.md。
文件名和文件里的栏目名跟着片子的语言走（看配音音色）：普通话简体如上；粤语、台湾音色用繁体（發佈文案.md、出處表.md）；英文用 video.mp4、cover.png、post.md、sources.md。
打印给 agent 看的情况（不写文件）：每个平台的成片时长和规格、旁白偏不偏满、出处表里要老师看一下的句子；最后一行：全部结束 / 有平台没做成。"""
import argparse, json, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from 检查 import 第三步平台, 记下

# ---------- 交付给老师的文件按片子的语言起名 ----------
NAMES = {'简': ('成片.mp4', '封面.png', '发布文案.md', '出处表.md'),
         '繁': ('成片.mp4', '封面.png', '發佈文案.md', '出處表.md'),
         'en': ('video.mp4', 'cover.png', 'post.md', 'sources.md')}
PUB = {'简': ('发布文案', '标题', '封面', '话题', '简介', '正文'),
       '繁': ('發佈文案', '標題', '封面', '話題', '簡介', '正文'),
       'en': ('Post', 'Title', 'Cover', 'Hashtags', 'Description', 'Body')}
# 出处表：制作过程里那份保持原样（检查、交付靠这些词读它），给老师的那份把表头、类别、状态、标题和「拿不准」换成片子的语言
SRC = {'繁': {'出处表': '出處表', '句': '句', '旁白': '旁白', '类别': '類別', '状态': '狀態', '出处 / 说明': '出處 / 說明', '课本结论': '課本結論',
              '例子和推算': '例子和推算', '不用核': '不用核', '已校验': '已校驗', '未校验': '未校驗', '已验算': '已驗算', '矛盾': '矛盾', '算错': '算錯',
              '拿不准': '拿不準', '无': '無'},
       'en': {'出处表': 'Sources', '句': 'Line', '旁白': 'Narration', '类别': 'Type', '状态': 'Status', '出处 / 说明': 'Source / note',
              '课本结论': 'Textbook fact', '例子和推算': 'Example / working', '不用核': 'No check needed', '已校验': 'Verified', '未校验': 'Unverified',
              '已验算': 'Worked out', '矛盾': 'Contradiction', '算错': 'Wrong working', '拿不准': 'Unsure', '无': 'None'}}
TRAD, SIMP = '們這個說學會時為來過還點與對應體國實現經處發後裏麼嘅係', '们这个说学会时为来过还点与对应体国实现经处发后里么'

# 「出处 / 说明」一栏里有三类字：资料自己的字（书名、章节名、原句）照原文不动；agent 自己写的说明按 edu-script 的规矩已是片子的语言；
# 剩下的是我们自己的定位格式——课标 MCP 拼出来的「第N页」「条目 N」、edu-script 模板里的「第 N 张 / 段」「模型补充（未经核查）」，
# 和表头一样是固定词，交付时按格式（不是逐字）换成片子的语言；英文表里夹在非中文之间的全角标点也是格式，换成半角。
_NUM = r'[\d?？]+(?:\s*[–\-~～至到、,，]\s*\d+)*'
_LOC = re.compile(rf'第(\s*)({_NUM})(\s*)([页頁张張段])')
_ENT = re.compile(r'(?:条目|條目)(?=\s*(?:编号|編號)?\s*[:：]?\s*\d)')
_ADD = re.compile(r'模型(?:补充|補充)[（(]未(?:经|經)核查[)）]')
LOC = {'简': {'页': '页', '頁': '页', '张': '张', '張': '张', '段': '段'}, '繁': {'页': '頁', '頁': '頁', '张': '張', '張': '張', '段': '段'}}
LOC_EN = {'页': ('p.', 'pp.'), '頁': ('p.', 'pp.'), '张': ('image', 'images'), '張': ('image', 'images'), '段': ('para.', 'paras.')}
ENT = {'简': '条目', '繁': '條目', 'en': 'entry'}
ADD = {'简': '模型补充（未经核查）', '繁': '模型補充（未經核查）', 'en': 'Model addition (not checked)'}
_HAN = re.compile(r'[\u3400-\u9fff]')


def 译出处(s, lang):
    """出处 / 说明 一格里的定位格式换成片子的语言，资料原文和说明不动"""
    if lang == 'en':
        def loc(m):
            n = re.sub(r'\s*[–\-~～至到]\s*', '–', m.group(2)).replace('？', '?')
            n = re.sub(r'\s*[、,，]\s*', ', ', n)
            one, many = LOC_EN[m.group(4)]
            return (many if re.search(r'[–,]', n) else one) + ' ' + n
        s = _LOC.sub(loc, s)
    else:
        s = _LOC.sub(lambda m: f'第{m.group(1)}{m.group(2)}{m.group(3)}{LOC[lang][m.group(4)]}', s)
    s = _ADD.sub(ADD[lang], _ENT.sub(ENT[lang], s))
    if lang == 'en':   # 括号里没有汉字的全角括号、两边最近的字都不是汉字的全角标点（我们拼格式用的）→ 半角；挨着中文书名、原句的不动
        s = re.sub(r'（([^（）]*)）', lambda m: m.group(0) if _HAN.search(m.group(1)) else f' ({m.group(1)})', s)
        out = list(s)
        for i, ch in enumerate(s):
            if ch not in '；、，：': continue
            l = next((c for c in reversed(s[:i]) if c.isalnum()), '')
            r = next((c for c in s[i + 1:] if c.isalnum()), '')
            if not _HAN.match(l) and not _HAN.match(r):
                out[i] = {'；': '; ', '、': ', ', '，': ', ', '：': ': '}[ch]
        s = re.sub(r'\(\s+', '(', re.sub(r' {2,}', ' ', ''.join(out))).replace(' )', ')')
    return s


def 语言(d):
    """片子的语言：英文音色（en-）是英文；其余看屏上的字（简体还是繁体，普通话配繁体字幕也算繁体），没有中文的是英文，看不出的按音色（zh-HK / zh-TW 繁体，其余简体）。"""
    try: L = json.loads((d / 'lesson.json').read_text(encoding='utf-8'))
    except Exception: return '简'
    v = str(L.get('voice') or '')
    if v.startswith('en-'): return 'en'
    s = ''.join(str(x.get('show') or x.get('say') or '') for x in L.get('lines', []))
    t, j = sum(s.count(c) for c in TRAD), sum(s.count(c) for c in SIMP)
    if t != j: return '繁' if t > j else '简'
    if not re.search(r'[\u3400-\u9fff]', s) and re.search(r'[A-Za-z]', s): return 'en'
    return '繁' if re.match(r'zh-(HK|TW)', v) else '简'


def 译出处表(md, lang):
    if lang not in SRC: return md   # 简体片：MCP 和模板本来就是简体，原样交
    m, out = SRC[lang], []
    for r in md.splitlines():
        if r.startswith('#'): r = r.replace('出处表：', m['出处表'] + ('：' if lang == '繁' else ': '), 1).replace('出处表', m['出处表'], 1)
        elif r.startswith('拿不准'):
            k = r[3:].lstrip('：:').strip()
            r = m['拿不准'] + ('：' if lang == '繁' else ': ') + (m['无'] if k == '无' else k)
        elif r.startswith('|') and not re.match(r'^\|[\s:|-]*$', r):
            c = r.replace('\\|', '\x00').strip().strip('|').split('|')
            if len(c) >= 4:
                c = [x.strip() for x in c]
                if c[0] == '句': c = [m.get(x, x) for x in c]                      # 表头
                else:
                    c[2], c[3] = m.get(c[2], c[2]), m.get(c[3], c[3])            # 类别、状态
                    if len(c) >= 5: c[4] = 译出处(c[4], lang)                    # 出处里的定位格式
                r = '| ' + ' | '.join(x.replace('\x00', '\\|') for x in c) + ' |'
        out.append(r)
    return '\n'.join(out) + ('\n' if md.endswith('\n') else '')


def probe(f):
    j = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height,r_frame_rate:format=duration', '-of', 'json', str(f)]))
    v = next(s for s in j['streams'] if s['codec_type'] == 'video'); n, m = v['r_frame_rate'].split('/')
    return {'尺寸': f'{v["width"]}×{v["height"]}', '帧率': round(int(n) / int(m), 2), '时长': round(float(j['format']['duration']), 1),
            '有声音': any(s['codec_type'] == 'audio' for s in j['streams'])}


def table_flags(md):
    """出处表里每行的状态，挑出要改的（矛盾 / 算错）。"""
    rows = [r for r in md.splitlines() if r.startswith('|') and r.count('|') > 4 and not re.match(r'^\|[\s:-]*\|', r) and '旁白' not in r.replace('\\|', '').split('|')[2]]
    cnt, bad, check = {}, [], []
    for r in rows:
        c = [x.strip().replace('\x00', '|') for x in r.replace('\\|', '\x00').strip('|').split('|')]   # 旁白里转义的 \| 不算分隔
        if len(c) < 4: continue
        st = c[3]; cnt[st] = cnt.get(st, 0) + 1
        if st in ('矛盾', '算错'): bad.append(f'{c[0]}「{c[1]}」：{st}——{c[4] if len(c) > 4 else ""}')
        elif st == '未校验' and c[2] == '课本结论': check.append(f'{c[0]}「{c[1]}」')
    return cnt, bad, check


def pacing(d, dur):
    """旁白有多满：字数 / 全片时长、说话时间占全片多少、句与句之间平均停多久（从配音的实测时间算）。"""
    f = d / 'build/tts/timing.json'
    if not f.exists() or not dur: return None
    L = json.loads(f.read_text(encoding='utf-8'))['lines']
    chars = round(sum(len(re.findall(r'[\u3400-\u9fff]', x.get('say', ''))) + 1.5 * len(re.findall(r'[A-Za-z0-9]+', x.get('say', ''))) for x in L))   # 和铺配音.py 一样：英文一个词按 1.5 字
    speak = sum(max(0, x.get('offset', 0) - x.get('onset', 0)) for x in L)
    tl = d / 'build/timeline.json'; gaps = []
    if tl.exists():
        t = json.loads(tl.read_text(encoding='utf-8')); t = t.get('lines', t) if isinstance(t, dict) else t
        st = sorted((x['start'], x['end']) for x in t if 'start' in x)
        gaps = [b[0] - a[1] for a, b in zip(st, st[1:])]
    return {'字数': chars, '每秒字数': round(chars / dur, 1), '说话占比': round(speak / dur, 2), '句间停': round(sum(gaps) / len(gaps), 1) if gaps else None}


def deliver(OUT, 课题, plats=None):
    """返回 (交付情况的行, 是否都做成了, {'成片': {平台: 规格}, '节奏': {平台: 节奏}})。"""
    OUT = Path(OUT); W = OUT / '制作过程' if (OUT / '制作过程').is_dir() else OUT
    plats = plats or 第三步平台(W)
    lines, extra = [f'# 交付说明：{课题}', ''], {'成片': {}, '节奏': {}}
    for pl in plats:
        d = W / f'3_{pl}'
        if not (d / 'out/成片.mp4').exists():
            lines += [f'## {pl}：没做成（没有 out/成片.mp4）', '']; continue
        q = OUT / '交付' / pl
        if q.exists(): shutil.rmtree(q)
        q.mkdir(parents=True)
        lang = 语言(d); 片, 封, 文, 表 = NAMES[lang]; P = PUB[lang]; sep = ': ' if lang == 'en' else '：'
        for s, t in [('out/成片.mp4', 片), ('out/封面.png', 封)]:
            if (d / s).exists(): shutil.copy(d / s, q / t)
        if (d / '核对/出处表.md').exists(): (q / 表).write_text(译出处表((d / '核对/出处表.md').read_text(encoding='utf-8'), lang), encoding='utf-8')
        pub = json.loads((d / '发布.json').read_text(encoding='utf-8')) if (d / '发布.json').exists() else {}
        cov = pub.get('封面') or {}
        txt = [f'# {pl} {P[0]}', '', f'**{P[1]}**{sep}{pub.get("标题", "")}', '', f'**{P[2]}**{sep}{cov.get("大字", "")}{" / " if lang == "en" else "／"}{cov.get("副标题", "")}', '',
               f'**{P[3]}**{sep}{" ".join("#" + t.lstrip("#") for t in pub.get("话题", []))}', '', f'**{P[4]}**{sep}{pub.get("简介", "")}', '']
        if pub.get('正文'): txt += [f'**{P[5]}**{sep}', '', pub['正文'], '']
        (q / 文).write_text('\n'.join(txt), encoding='utf-8')
        info = probe(q / 片)
        lines += [f'## {pl}', '', f'- 发布文案：标题「{pub.get("标题", "")}」；话题 {" ".join("#" + t.lstrip("#") for t in pub.get("话题", []))}；简介「{pub.get("简介", "")}」',
                  f'- 成片：{info["时长"]} 秒，{info["尺寸"]}，{info["帧率"]} fps' + ('' if info['有声音'] else '，**没有声音**') + f'（交付/{pl}/{片}）',
                  f'- 封面：{"有" if (q / 封).exists() else "**没有**"}']
        pace = pacing(d, info['时长'])
        if pace:
            warn = pace['说话占比'] > 0.75 or pace['每秒字数'] > 3.3
            lines.append(f"- 节奏：旁白 {pace['字数']} 字，平均每秒 {pace['每秒字数']} 字，说话占全片 {pace['说话占比']:.0%}，句间平均停 {pace['句间停']} 秒"
                         + ('（<span style="color:red">偏满，学生可能跟不上</span>：建议每秒约 3 字、说话不超过 75%）' if warn else ''))
            extra['节奏'][pl] = pace
        if (d / '核对/出处表.md').exists():
            md = (d / '核对/出处表.md').read_text(encoding='utf-8'); cnt, bad, check = table_flags(md)
            lines.append('- 出处表：' + '、'.join(f'{k} {v}' for k, v in cnt.items()))
            lines += [f'  - 要改：{b}' for b in bad]
            unsure = re.search(r'拿不准[:：]\s*(.+)', md); unsure = [] if not unsure or unsure.group(1).strip() in ('无', '') else re.findall(r'l\d+[a-z]?', unsure.group(1))
            rows, srcs = {}, []   # 句号 → 旁白；已校验那些对的是哪几份资料
            for r in md.splitlines():
                c = [x.strip() for x in r.replace('\\|', '\x00').strip('|').split('|')]
                if r.startswith('| l') and len(c) > 1: rows[c[0]] = c[1].replace('\x00', '|')
                if r.startswith('| l') and len(c) > 4 and c[3] == '已校验':
                    m = re.search(r'《[^》]+》|[^\s|（(，。；;：:]*?[一二三四五六七八九]年级[上下]册', c[4])   # 教材「人教版数学八年级下册」或老师的文件《…》
                    name = m.group(0) if m else (c[4].split()[0] if re.search('条目|條目', c[4]) else '')   # 老师存进库的资料：出处开头就是资料名
                    if name and name not in srcs: srcs.append(name)
            if srcs: lines.append('- 已校验的出处：' + '；'.join(srcs[:4]))
            if cnt.get('已验算'): lines.append(f'- 例子和推算：{cnt["已验算"]} 处都验算过')
            if '资料库里没有这门课的资料' in md:   # 没资料的学科：不逐句请老师确认，只说拿不准的
                lines.append('  - 这门课资料库里还没有课本，课本结论都没法对出处（已按常识核过）' + ('；拿不准：' + '；'.join(f'{i}「{rows.get(i, "")}」' for i in unsure) if unsure else '，没有拿不准的'))
            else:
                lines += [f'  - 请老师确认（课本结论查不到出处）：{b}' for b in check] + [f'  - 拿不准：{i}「{rows.get(i, "")}」' for i in unsure if not any(b.startswith(i + '「') for b in check)]
        else: lines.append('- 出处表：**核对没做成**')
        lines.append('')
        extra['成片'][pl] = info
        记下(d, '交付')
    ok = bool(plats) and all(any((OUT / '交付' / pl / n[0]).exists() for n in NAMES.values()) for pl in plats)
    return lines, ok, extra


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='交付：整理成片和说明')
    ap.add_argument('out'); ap.add_argument('--课题', dest='topic')
    a = ap.parse_args()
    OUT = Path(a.out).resolve()
    ti = next((p for p in (OUT / '制作过程/2_平台/TEACHER_INPUT.md', OUT / '2_平台/TEACHER_INPUT.md') if p.exists()), OUT / '2_平台/TEACHER_INPUT.md')
    topic = a.topic or (ti.read_text(encoding='utf-8').split('\n')[2].strip() if ti.exists() else OUT.name)
    from 检查 import check
    bad = [(w, f) for ok_, w, f in check(OUT) if not ok_]
    if bad:   # 没照流程做完的不交付：先补
        print('不能交付：下面这些没做或没照流程做。先照 Fix 补上，再跑交付。')
        for w, f in bad: print(f'✗ {w}\n    Fix：{f}')
        sys.exit(3)
    lines, ok, _ = deliver(OUT, topic)
    print('\n'.join(lines))
    print(f'{"全部结束：都做成了" if ok else "有平台没做成"}。给老师的文件在 {OUT / "交付"}')
    sys.exit(0 if ok else 3)
