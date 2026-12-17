"""检查：一条片做到哪一步了、前面每一步是不是照这套 Skill 做的。每一步开始前跑一次，交付前 交付.py 也会跑。
用法：python 检查.py <输出目录> [--到 脚本|平台|画面|后期|核对]   （查到这一步为止，含这一步；不写就查到核对）
每项打印 ✓ 或 ✗；✗ 下面一行「Fix：」写怎么补。有 ✗ 就退出码 1：先照 Fix 补上，再往下做，不要跳过、不要换别的做法。"""
import argparse, json, sys
from pathlib import Path

STEPS = ['脚本', '平台', '画面', '后期', '核对']
PLATS = ['抖音', 'B站', '小红书']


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
        item(f.exists() and ('已校验' in f.read_text() or '未校验' in f.read_text()), '第 1 步 脚本：1_脚本/脚本.md（知识点带「已校验 / 未校验」）',
             '回第 1 步：按 edu-script 查资料、写 1_脚本/脚本.md')
    if n >= 2:
        pl = [p for p in PLATS if (W / '2_平台' / p / '发布.json').exists() and (W / '2_平台' / p / 'TEACHER_INPUT.md').exists()]
        item(bool(pl), '第 2 步 平台：2_平台/<平台>/TEACHER_INPUT.md 和 发布.json',
             '回第 2 步：按 edu-platform 写 response.json，再跑它的 拆分.py')
    plats = [p for p in PLATS if (W / f'3_{p}').is_dir()]
    if n >= 3:
        item(bool(plats), '第 3 步：有 3_<平台>/ 目录', '把 2_平台/<平台>/ 整个复制成 3_<平台>/，在里面按 edu-video 做')
    for p in plats:
        d = W / f'3_{p}'
        if n >= 3:
            item((d / 'lesson.json').exists(), f'{p} 画面：lesson.json（台词表）', '按 edu-video 第 1 步写 lesson.json')
            item(marker(d / 'build/tts/timing.json', 'tts.py') and (d / 'build/narration.wav').exists(),
                 f'{p} 画面：配音是 edu-video 的 tts.py 配的（build/tts/timing.json、build/narration.wav）',
                 '按 edu-video 第 2 步：python <edu-video>/scripts/tts.py lesson.json build/tts，再跑 铺配音.py。不准用系统自带的配音（如 say）')
            item((d / 'out/picture.mp4').exists() and marker(str(d / 'out/picture.mp4') + '.json', '渲染.mjs'),
                 f'{p} 画面：out/picture.mp4 是 edu-video 的 渲染.mjs 渲染的',
                 '按 edu-video：写 index.html、scene.js，跑 预览.mjs 看截图，再跑 渲染.mjs。不准自己写渲染、做幻灯片')
        if n >= 4:
            item((d / 'out/成片.mp4').exists() and marker(str(d / 'out/成片.mp4') + '.json', '压字幕.py') and (d / 'out/成片.srt').exists(),
                 f'{p} 后期：out/成片.mp4 是 edu-subtitle 的 压字幕.py 出的（数字人、配乐之后）',
                 '按顺序用 edu-avatar 加数字人、edu-music 配乐、edu-subtitle 压字幕（压字幕.py 出 out/成片.mp4）')
        if n >= 5:
            f = d / '核对/出处表.md'
            item(f.exists() and '| 句 |' in f.read_text(), f'{p} 核对：核对/出处表.md',
                 '按 edu-script「核对成片旁白」写 3_<平台>/核对/出处表.md')
    return rows


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--到', dest='upto', choices=STEPS, default='核对')
    a = ap.parse_args(); rows = check(a.out, a.upto); bad = 0
    for ok, what, fix in rows:
        print(('✓ ' if ok else '✗ ') + what)
        if not ok: print('    Fix：' + fix); bad += 1
    print(f'到「{a.upto}」为止都照流程做了，可以往下。' if not bad else f'有 {bad} 项没做或没照流程做：先照 Fix 补上，再往下。补不了就停下告诉老师卡在哪，不要换别的做法。')
    sys.exit(1 if bad else 0)
