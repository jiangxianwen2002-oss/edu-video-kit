"""检查：一条片做到哪一步了、前面每一步是不是照这套 Skill 做的。edu 下一步、edu 交付都用它（一般不用单独跑）。
用法：python 检查.py <输出目录> [--到 脚本|平台|画面|后期|核对]   （查到这一步为止，含这一步；不写就查到核对）
每项打印 ✓ 或 ✗；✗ 下面一行「Fix：」写怎么补。有 ✗ 就退出码 1：先照 Fix 补上，再往下做，不要跳过、不要换别的做法。"""
import argparse, hashlib, json, sys
from pathlib import Path

STEPS = ['脚本', '平台', '画面', '后期', '核对']
PLATS = ['抖音', 'B站', '小红书']   # 默认三个平台排前面；老师点的别的平台（快手、YouTube…）按目录名认


def 排平台(names): return sorted(set(names), key=lambda p: (PLATS.index(p) if p in PLATS else len(PLATS), p))
def 第二步平台(W):   # 2_平台/<平台>/ 里拆好了的
    s = W / '2_平台'
    return 排平台(d.name for d in s.iterdir() if d.is_dir() and (d / '发布.json').exists() and (d / 'TEACHER_INPUT.md').exists()) if s.is_dir() else []
def 第三步平台(W): return 排平台(d.name[2:] for d in W.glob('3_*') if d.is_dir())


def 指纹(d, *pats):
    """d 下这些文件（可用通配）内容的指纹：内容没变，指纹就不变（只是重写一遍也一样）。"""
    h = hashlib.md5()
    for pat in pats:
        for f in sorted(Path(d).glob(pat)):
            if f.is_file(): h.update(f.name.encode()); h.update(f.read_bytes())
    return h.hexdigest()


# 每步用到的输入：edu 跑完一步，把这些文件的指纹记在 build/步骤.json；之后输入变了，这一步做出来的就是旧的
输入 = {'配音': ('lesson.json',),
       '渲染': ('build/timeline.json', 'build/narration.wav', '*.html', '*.js', '*.css'),
       '后期': ('out/picture.mp4', 'build/timeline.json', 'build/narration.wav', 'out/版面.json'),
       '交付': ('out/成片.mp4', 'out/封面.png', '发布.json', '核对/出处表.md')}


def 记下(d, step):
    f = Path(d) / 'build/步骤.json'; f.parent.mkdir(parents=True, exist_ok=True)
    g = json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}
    g[step] = 指纹(d, *输入[step]); f.write_text(json.dumps(g, ensure_ascii=False), encoding='utf-8')


def 过期(d, step):
    f = Path(d) / 'build/步骤.json'
    g = json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}
    return step in g and g[step] != 指纹(d, *输入[step])


def 交付过(OUT, W, p):
    """这个平台现在这一版交付过没有：看交付时记下的指纹，不看交付出去的文件叫什么（文件名跟着片子的语言变）。交付以后又改了的，算没交付。"""
    d = Path(W) / f'3_{p}'; f = d / 'build/步骤.json'
    return (Path(OUT) / '交付' / p).is_dir() and f.exists() and '交付' in json.loads(f.read_text(encoding='utf-8')) and not 过期(d, '交付')


def marker(f, who):
    """f 旁边的标记（或 f 本身的「由」字段）说明是 who 做的。"""
    try:
        d = json.loads(Path(f).read_text(encoding='utf-8'))
        return who in str(d.get('由', ''))
    except Exception:
        return False


def check(OUT, upto='核对'):
    OUT = Path(OUT); W = OUT / '制作过程' if (OUT / '制作过程').is_dir() else OUT
    n = STEPS.index(upto) + 1; rows = []
    def item(ok, what, fix): rows.append((ok, what, fix))

    if n >= 1:
        f = W / '1_脚本/脚本.md'
        item(f.exists() and (any(k in f.read_text(encoding='utf-8') for k in ('已校验', '未校验'))), '第 1 步 脚本：1_脚本/脚本.md（知识点带「已校验 / 未校验」）',
             '回第 1 步：按 edu-script 查资料、写 1_脚本/脚本.md（跑 edu 下一步 看要求）')
    if n >= 2:
        pl = 第二步平台(W)
        item(bool(pl), '第 2 步 平台：2_平台/<平台>/TEACHER_INPUT.md 和 发布.json',
             '回第 2 步：按 edu-platform 写 2_平台/response.json，再跑 edu 拆分')
    plats = 第三步平台(W)
    if n >= 3:
        item(bool(plats), '第 3 步：有 3_<平台>/ 目录', '跑 edu 拆分（决策模式先过第一关、跑 edu 放行 讲法）')
    for p in plats:
        d = W / f'3_{p}'
        if n >= 3:
            item((d / 'lesson.json').exists(), f'{p} 画面：lesson.json（台词表）', '按 edu-video 写 3_<平台>/lesson.json')
            item(marker(d / 'build/tts/timing.json', 'tts.py') and (d / 'build/narration.wav').exists(),
                 f'{p} 画面：配音是 edu-video 的 tts.py 配的（build/tts/timing.json、build/narration.wav）',
                 '跑 edu 配音 <出> <平台>。不准用系统自带的配音（如 say）')
            item((d / 'out/picture.mp4').exists() and marker(str(d / 'out/picture.mp4') + '.json', '渲染.mjs'),
                 f'{p} 画面：out/picture.mp4 是 edu-video 的 渲染.mjs 渲染的',
                 '按 edu-video 写 index.html、scene.js，跑 edu 预览 看截图，再跑 edu 渲染。不准自己写渲染、做幻灯片')
            if 过期(d, '配音'):
                item(False, f'{p} 画面：配音跟台词对不上（lesson.json 在配音之后改过）', '跑 edu 配音 <出> <平台>，再渲染、后期')
            if 过期(d, '渲染'):
                item(False, f'{p} 画面：画面是旧的（台词、配音或动画在渲染之后改过）', '跑 edu 渲染 <出> <平台>，再后期')
        if n >= 4:
            item((d / 'out/成片.mp4').exists() and marker(str(d / 'out/成片.mp4') + '.json', '压字幕.py') and (d / 'out/成片.srt').exists(),
                 f'{p} 后期：out/成片.mp4 是 edu-subtitle 的 压字幕.py 出的（数字人、配乐之后）',
                 '跑 edu 后期 <出> <平台>（数字人 → 配乐 → 字幕一条命令做完）')
            if 过期(d, '后期'):
                item(False, f'{p} 后期：成片是旧的（画面或配音在后期之后改过）', '跑 edu 后期 <出> <平台>（没写的选项沿用上次）')
        if n >= 5:
            f = d / '核对/出处表.md'
            item(f.exists() and '| 句 |' in f.read_text(encoding='utf-8'), f'{p} 核对：核对/出处表.md',
                 '跑 edu 核对 <出> <平台>，再按 edu-script「核对成片旁白」写 核对/出处表.md')
            k = d / '核对/lesson.json'
            if f.exists() and k.exists() and (d / 'lesson.json').exists() and k.read_bytes() != (d / 'lesson.json').read_bytes():
                item(False, f'{p} 核对：台词在核对之后改过，出处表是旧的', '跑 edu 核对 <出> <平台>，按新台词更新 核对/出处表.md')
    return rows


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--到', dest='upto', choices=STEPS, default='核对')
    a = ap.parse_args(); rows = check(a.out, a.upto); bad = 0
    for ok, what, fix in rows:
        print(('✓ ' if ok else '✗ ') + what)
        if not ok: print('    Fix：' + fix); bad += 1
    print(f'到「{a.upto}」为止都照流程做了，可以往下。' if not bad else f'有 {bad} 项没做或没照流程做：先照 Fix 补上，再往下。补不了就停下告诉老师卡在哪，不要换别的做法。')
    sys.exit(1 if bad else 0)
