"""edu：一句话出片的命令行。顺序和工具由它管，agent 只写内容（知识点、台词、网页动画），然后反复跑「下一步」照着做。

用法（都用 uv run --project <仓库> python <本文件> 跑）：
  开始 "<老师原话>" [--名 短课题] [--平台 抖音] [--时长 秒] [--附件 文件 …] [--老师 档案目录] [--决策] [--出 目录]   建好出片目录，写好需求
  下一步 <出> [平台]               查做到哪了（子代理写上自己的平台，只看这个平台），打印现在要写什么、跑哪条命令（每做完一件事就跑一次）
  拆分 <出>                         平台那步：把 2_平台/response.json 拆成各平台版本（不是决策模式就直接开工画面）
  放行 <出> 讲法 | 画面 <平台>      决策模式：老师在这一关放行后跑
  配音 <出> <平台> [--时长 秒]      按 lesson.json 配音、铺成旁白（tts.py + 铺配音.py）；--时长 只在老师后来改了时长时写；老师没定时长的，内容需要时自动放宽
  预览 <出> <平台> [--at 2,10,20] [--给老师]   截图自查（不写 --at 就按台词均匀取几张；决策模式下 --给老师 截给老师看的图）
  渲染 <出> <平台> [--fps 30]       逐帧渲染、合成带声音的画面；有 cover.html 的顺带出封面
  后期 <出> <平台> [数字人、配乐、字幕的选项]   数字人 → 配乐 → 字幕，出 out/成片.mp4
  核对 <出> <平台>                  备好核对材料，之后写 核对/出处表.md
  交付 <出>                         全部检查通过才出 交付/<平台>/ 四样，并打印要跟老师说的
  检查 <出> [--到 脚本|平台|画面|后期|核对]
命令失败会打印 ✗ 和 Fix：照 Fix 做；做不到就停下告诉老师卡在哪，不要换别的做法。"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

# Windows 管道可能默认使用 GBK，无法输出 ✓ / ✗。同时统一后续 Python 子进程的编码。
if __name__ == '__main__' and sys.platform == 'win32':
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    os.environ['PYTHONUTF8'] = '1'
    os.environ['PYTHONIOENCODING'] = 'utf-8'

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from 检查 import check, STEPS, 交付过, 记下, 指纹, 第二步平台, 第三步平台

ME = Path(__file__).resolve()


def skill(name):
    """各步 Skill 的目录：发布包里在 skills/<名字>，项目里在 上层 / 中层 / 合成层。"""
    for d in [HERE.parents[1] / name] + [HERE.parents[2] / g / name for g in ('上层', '中层', '合成层', '流水线')]:
        if (d / 'SKILL.md').exists(): return d
    sys.exit(f'✗ 找不到 {name}\n    Fix：整个仓库要在一起（skills/ 下有 {name}），不能只拷 edu-make')


def repo():
    for d in (HERE.parents[2], HERE.parents[3]):
        if (d / 'pyproject.toml').exists(): return d
    return HERE.parents[2]


EDU = f'uv run --project "{repo()}" python "{ME}"'
HOME = Path(os.environ.get('EDU_HOME') or Path.home() / '教学视频')


def W(out): return Path(out) / '制作过程'


def run(cmd, cwd, what):
    print(f'· {what}…', flush=True)
    r = subprocess.run([str(c) for c in cmd], cwd=cwd)
    if r.returncode:
        sys.exit(f'✗ {what}没成功（退出码 {r.returncode}，报错见上）\n    Fix：照上面的报错处理——台词、页面、参数的问题就改好；连不上网（如 Cannot connect）就等一下、检查网络或允许 agent 联网；然后再跑同一条命令。处理不了就停下告诉老师卡在这一步，不要换别的做法')


def gates(out):
    f = W(out) / '关卡.json'
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}


def decision(out):
    f = W(out) / '2_平台/TEACHER_INPUT.md'
    return f.exists() and '决策模式' in f.read_text(encoding='utf-8')


def size_of(d, cover=False):
    """视频尺寸看 SPEC.md（没写就竖屏 1080x1920）；封面小红书 3:4，其它竖版。"""
    if cover: return '1080x1440' if '小红书' in d.name else '1080x1920'
    m = re.search(r'(\d{3,4})\s*[×x]\s*(\d{3,4})', (d / 'SPEC.md').read_text(encoding='utf-8')) if (d / 'SPEC.md').exists() else None
    return f'{m.group(1)}x{m.group(2)}' if m else '1080x1920'


# ---------- 开始 ----------
def 开始(a):
    课题 = a.话.strip()
    短 = re.sub(r'[\\/:*?<>|\s"]', '', a.名 or 课题)[:16]
    out = Path(a.出) if a.出 else HOME / '出片' / f'{time.strftime("%m%d%H%M")}_{短}'
    chk = repo() / '自检.py'; stamp = HOME / '.自检通过'
    if chk.exists() and (not stamp.exists() or stamp.read_text(encoding='utf-8').strip() != time.strftime('%Y-%m-%d')):   # 当天第一次开工先自检
        print('· 自检这台电脑…', flush=True)
        if subprocess.run([sys.executable, str(chk)]).returncode:
            sys.exit('✗ 自检有没过的项（见上）\n    Fix：照每项的 Fix 补好（能直接装的直接装，要老师动手的请老师做），再跑同一条「开始」')
        HOME.mkdir(parents=True, exist_ok=True); stamp.write_text(time.strftime('%Y-%m-%d'), encoding='utf-8')
    for f in a.附件 or []:   # 先查文件都在，再建目录
        if not Path(f).expanduser().exists(): sys.exit(f'✗ 找不到老师给的文件 {f}\n    Fix：问老师要这份文件（或正确的位置），拿到后再跑「开始」')
    w = W(out); (w / '1_脚本').mkdir(parents=True, exist_ok=True); (w / '2_平台').mkdir(parents=True, exist_ok=True)
    names = []
    if a.附件:   # 只存一份在 制作过程/附件/，各步都到这里读，不再复制
        (w / '附件').mkdir(exist_ok=True)
        for f in a.附件:
            f = Path(f).expanduser(); shutil.copy2(f, w / '附件' / f.name); names.append(f.name)
    ti = ['# 老师的需求', '', 课题]
    if names: ti.append('老师给的文件（在 制作过程/附件/ 里）：' + '、'.join(names))
    if a.老师: ti.append(f'老师档案：{Path(a.老师).expanduser().resolve()}（配音用老师本人的声音，数字人用档案里的形象）')
    if a.平台: ti.append(f'要出的平台：{a.平台}')
    if a.时长: ti.append(f'老师定的时长：{a.时长:g} 秒')
    if a.决策: ti.append('决策模式')
    (w / '2_平台/TEACHER_INPUT.md').write_text('\n'.join(ti) + '\n', encoding='utf-8')
    print(f'出片目录：{out}\n以后的命令都用这个目录。\n时长：' + (f'老师定的 {a.时长:g} 秒。' if a.时长 else '老师没定，按平台和内容来（其实说了的，配音那条命令加上 --时长 秒）。'))
    下一步(argparse.Namespace(out=str(out), 平台=None))


# ---------- 下一步 ----------
def 下一步(a):
    out = Path(a.out); w = W(out); g = gates(out); dec = decision(out)
    say = lambda *ls: print('\n'.join(ls))
    if not (w / '2_平台/TEACHER_INPUT.md').exists():
        return say('✗ 这不是用「开始」建的出片目录', f'    Fix：先跑 {EDU} 开始 "<老师原话>" [--附件 …]')
    rows = check(out)
    def ok(prefix): return all(r[0] for r in rows if r[1].startswith(prefix))
    es, ep, ev = skill('edu-script'), skill('edu-platform'), skill('edu-video')
    if not ok('第 1 步'):
        return say('现在：第 1 步 脚本。', f'读 {es}/SKILL.md，按它在 {w}/1_脚本/ 写 脚本.md（老师给的文件在 {w}/附件/）。',
                   f'查课标：能用课标 MCP（curriculum_*）就用；没有就用 {EDU.replace(str(ME), str(repo() / "mcp/curriculum/查课标.py"))} <工具名> \'<JSON 参数>\'。',
                   f'写好后跑：{EDU} 下一步 "{out}"')
    if not ok('第 2 步'):
        return say('现在：第 2 步 平台。', f'读 {ep}/SKILL.md，在 {w}/2_平台/ 里按它写 request.md、response.json（需求已写好在 TEACHER_INPUT.md，知识点用 1_脚本/脚本.md）。',
                   f'写好 response.json 后跑：{EDU} 拆分 "{out}"')
    if dec and not g.get('讲法'):
        return say('现在：决策模式第一关（讲法）。按 edu-make 的「决策模式的两个关卡」把 2_平台/<平台>/方案卡.md 给老师看、问 待定.json 的题。',
                   f'老师放行后跑：{EDU} 放行 "{out}" 讲法；老师要改就照 edu-platform「收到老师的选择」改好，再问一次。')
    plats = 第三步平台(w)
    if not plats:
        return say(f'还没有 3_<平台>/：跑 {EDU} 拆分 "{out}"')
    if getattr(a, '平台', None):   # 子代理只管自己那个平台
        if a.平台 not in plats: return say(f'✗ 没有 3_{a.平台}/', f'    Fix：平台名照 3_<平台>/ 写（现在有：{"、".join(plats)}）')
        plats = [a.平台]
    for p in plats:
        d = w / f'3_{p}'
        def okp(prefix): return all(r[0] for r in rows if r[1].startswith(f'{p} {prefix}'))
        if not okp('画面'):
            tts = (d / 'build/tts/timing.json').exists() and okp('画面：配音')
            if not tts:
                return say(f'现在：第 3 步 画面（{p}）——先写台词、配音。', f'读 {ev}/SKILL.md 的「扩写」「分镜」和「制作」第 1 小步，在 {d}/ 写 request.md、response.json、dense_prompt.md、BRIEF.md、SPEC.md、lesson.json。'
                           + (f'老师的原始材料在 {w}/附件/（图片已放进 assets/；课件、文档里的图要用就转出来放进 assets/）。' if (w / '附件').is_dir() else ''),
                           f'写好 lesson.json 后跑：{EDU} 配音 "{out}" {p}（片长按需求定；报放不下就照提示删那么多字，再跑同一条）')
            if dec and not g.get('画面', {}).get(p):
                if not (d / 'preview/给老师').is_dir():
                    return say(f'现在：第 3 步 画面（{p}）——写动画，截给老师看的图（决策模式）。', f'按 {ev}/SKILL.md「制作」第 3、4 小步在 {d}/ 写 index.html、scene.js（要叠字幕、数字人的写好 out/版面.json）。',
                               f'自查：{EDU} 预览 "{out}" {p}（要看哪几秒就加 --at 秒,秒）；修好后截给老师：{EDU} 预览 "{out}" {p} --给老师')
                return say('现在：决策模式第二关（画面）。按 edu-make「第二关」跑画面卡给老师看、问老师。', f'老师放行后跑：{EDU} 放行 "{out}" 画面 {p}；要改就改好重新截图再问。')
            return say(f'现在：第 3 步 画面（{p}）——写动画、预览、渲染。', f'按 {ev}/SKILL.md「制作」第 3、4、7 小步在 {d}/ 写 index.html、scene.js（要叠字幕、数字人的写好 out/版面.json；要封面的写 cover.html）。',
                       f'自查截图：{EDU} 预览 "{out}" {p}（要看哪几秒就加 --at 秒,秒），看图修好问题。', f'然后渲染：{EDU} 渲染 "{out}" {p}')
        if not okp('后期'):
            return say(f'现在：第 4 步 后期（{p}）。', f'按 TEACHER_INPUT.md 里老师对数字人、配乐、字幕的要求定选项（细节见 edu-avatar、edu-music、edu-subtitle 的 SKILL.md），然后跑：',
                       f'{EDU} 后期 "{out}" {p} [--外观 预设名 | --老师 档案目录 | --不要数字人] [--情绪 轻快|平静|思考|温暖|俏皮 | --曲子 文件 | --不要配乐] [--不要字幕]')
        if not okp('核对'):
            return say(f'现在：第 5 步 核对（{p}）。', f'先跑：{EDU} 核对 "{out}" {p}', f'再读 {es}/SKILL.md「核对成片旁白」，在 {d}/核对/ 写 出处表.md。写好后跑 {EDU} 下一步 "{out}"')
    if getattr(a, '平台', None):
        return say(f'{a.平台} 的画面、后期、核对都做完了。交回去，由总调度一起交付。')
    if not all(交付过(out, w, p) for p in plats):
        return say('现在：交付。', f'跑：{EDU} 交付 "{out}"，然后照 edu-make「交付」那步跟老师说。')
    say('这条片已经交付。老师要改哪里，按 edu-make「做好以后老师要改」的表重跑对应命令，改完再跑交付。')


# ---------- 各步命令 ----------
def 拆分(a):
    out = Path(a.out); w = W(out)
    if not (w / '2_平台/response.json').exists(): sys.exit(f'✗ 没有 2_平台/response.json\n    Fix：先按 edu-platform 写好它')
    run([sys.executable, skill('edu-platform') / 'scripts/拆分.py', 'response.json'], w / '2_平台', '拆成各平台版本')
    if not decision(out): 开工画面(out)
    下一步(argparse.Namespace(out=str(out), 平台=None))


IMG = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg'}


def 开工画面(out):
    w = W(out)
    for p in 第二步平台(w):
        s, d = w / '2_平台' / p, w / f'3_{p}'
        if (s / '发布.json').exists() and not d.exists():
            shutil.copytree(s, d)
            for f in ('方案卡.md', '待定.json'): (d / f).unlink(missing_ok=True)
            for f in (w / '附件').glob('*') if (w / '附件').is_dir() else []:   # 老师给的图片画面可能要用，放进 assets/；课件、文档不复制，要用里面的图再转出来放进 assets/
                if f.suffix.lower() in IMG: (d / 'assets').mkdir(exist_ok=True); shutil.copy2(f, d / 'assets' / f.name)
            ti = d / 'TEACHER_INPUT.md'
            if decision(out) and '决策模式' not in ti.read_text(encoding='utf-8'): ti.write_text(ti.read_text(encoding='utf-8').rstrip() + '\n\n决策模式\n', encoding='utf-8')
            print(f'· 开了 3_{p}/')


def 放行(a):
    out = Path(a.out); g = gates(out)
    if a.关 == '讲法': g['讲法'] = True; 开工画面(out)
    else:
        if not a.平台: sys.exit('✗ 要写哪个平台：放行 <出> 画面 <平台>')
        g.setdefault('画面', {})[a.平台] = True
    (W(out) / '关卡.json').write_text(json.dumps(g, ensure_ascii=False), encoding='utf-8')
    下一步(argparse.Namespace(out=str(out), 平台=None))


def pdir(a):
    d = W(a.out) / f'3_{a.平台}'
    if not d.is_dir(): sys.exit(f'✗ 没有 3_{a.平台}/\n    Fix：先跑「拆分」（决策模式先过第一关、跑「放行 讲法」）')
    return d


默认片长 = {'抖音': 40, '小红书': 75, 'B站': 120}
定时长 = re.compile(r'^老师定的时长：(\d+(?:\.\d+)?) 秒$', re.M)   # 只由「开始 --时长」「配音 --时长」写；老师话里的时长由 agent 听懂后换成秒数，程序不去原话里找字


def 写时长(f, 秒):
    t = f.read_text(encoding='utf-8'); line = f'老师定的时长：{秒:g} 秒'
    f.write_text(定时长.sub(line, t) if 定时长.search(t) else t.rstrip() + f'\n\n{line}\n', encoding='utf-8')


def 片长(a, d):
    """目标片长和最多能放宽到多少。老师定了时长的，照它（最多多 10%）；没定的，用平台那步给这一版定的时长（response.json 的「时长」），内容需要时最多放宽一半。"""
    if a.时长: 写时长(d / 'TEACHER_INPUT.md', a.时长)
    for f in (d / 'TEACHER_INPUT.md', W(a.out) / '2_平台/TEACHER_INPUT.md'):   # 只改过这个平台的，以这个平台的为准
        m = 定时长.search(f.read_text(encoding='utf-8')) if f.exists() else None
        if m:
            老师 = float(m.group(1)); return f'{老师:g}', f'{老师 * 1.1:g}', f'目标 {老师:g} 秒（老师定的，最多 {老师 * 1.1:g} 秒）'
    f = W(a.out) / '2_平台/response.json'
    版本 = json.loads(f.read_text(encoding='utf-8')).get('版本', []) if f.exists() else []
    dur = next((v['时长'] for v in 版本 if v.get('平台') == a.平台 and isinstance(v.get('时长'), (int, float)) and v['时长'] > 0), None) or 默认片长.get(a.平台, 60)
    return f'{dur:g}', f'{dur * 1.5:g}', f'目标 {dur:g} 秒（老师没定时长，内容需要时最多放宽到 {dur * 1.5:g} 秒）'


def 配音(a):
    d = pdir(a); ev = skill('edu-video')
    if not (d / 'lesson.json').exists(): sys.exit('✗ 没有 lesson.json\n    Fix：按 edu-video「制作」第 1 小步写好台词表')
    run([sys.executable, ev / 'scripts/tts.py', 'lesson.json', 'build/tts'], d, '配音（tts.py）')
    dur, cap, why = 片长(a, d)
    print(f'· 片长：{why}', flush=True)
    run([sys.executable, ev / 'scripts/铺配音.py', 'lesson.json', 'build/tts/timing.json', '--dur', dur, '--max', cap, '--out', 'build'], d, '铺成旁白（铺配音.py）')
    记下(d, '配音')
    下一步(argparse.Namespace(out=a.out, 平台=None))


def 预览(a):
    d = pdir(a); at = a.at
    if not at:   # 没写就按台词取：给老师 5 张（头到尾），自查 4 张，每张落在那句话说到一半
        tl = d / 'build/timeline.json'
        if not tl.exists(): sys.exit('✗ 还没配音\n    Fix：先跑「配音」')
        ls = json.loads(tl.read_text(encoding='utf-8'))['lines']; n = min(5 if a.给老师 else 4, len(ls))
        at = ','.join(f'{(ls[round(i * (len(ls) - 1) / max(n - 1, 1))]["start"] + ls[round(i * (len(ls) - 1) / max(n - 1, 1))]["end"]) / 2:.1f}' for i in range(n))
    cmd = ['node', skill('edu-video') / 'scripts/预览.mjs', '.', '--size', a.size or size_of(d), '--at', at]
    if a.给老师: cmd += ['--outdir', 'preview/给老师']
    run(cmd, d, '截图')
    if a.给老师:
        run([sys.executable, HERE / '画面卡.py', d], d, '生成画面卡')
        print(f'画面卡：{d / "画面卡.html"}。按 edu-make「第二关」给老师看、问老师。')
    else:
        print(f'截图在 {d / "preview"}，逐张看，修好问题。')


def 渲染(a):
    d = pdir(a); out = Path(a.out); ev = skill('edu-video')
    if decision(out) and not gates(out).get('画面', {}).get(a.平台): sys.exit('✗ 决策模式下画面还没放行\n    Fix：先过第二关，老师放行后跑「放行 <出> 画面 <平台>」')
    tl = d / 'build/timeline.json'
    if not tl.exists(): sys.exit('✗ 还没配音\n    Fix：先跑「配音」')
    dur = json.loads(tl.read_text(encoding='utf-8'))['dur']; sz = a.size or size_of(d)
    run(['node', ev / 'scripts/渲染.mjs', '.', '--size', sz, '--fps', a.fps, '--dur', dur, '--out', 'out/picture.mp4'], d, '逐帧渲染（渲染.mjs）')
    run(['ffmpeg', '-v', 'error', '-y', '-i', 'out/picture.mp4', '-i', 'build/narration.wav', '-map', '0:v', '-map', '1:a', '-vf', 'scale=in_range=full:out_range=limited',
         '-color_range', 'tv', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-shortest', 'out/final.mp4'], d, '合成带声音的画面')
    记下(d, '渲染')
    if (d / 'cover.html').exists():
        run(['node', ev / 'scripts/预览.mjs', '.', '--page', 'cover.html', '--size', size_of(d, cover=True), '--at', '0', '--outdir', 'out/封面'], d, '出封面')
        pngs = sorted((d / 'out/封面').glob('*.png'))
        if pngs: shutil.copy(pngs[0], d / 'out/封面.png'); print('· 封面：out/封面.png，看一眼字清楚、没出界')
    下一步(argparse.Namespace(out=a.out, 平台=None))


def 后期(a):
    """数字人 → 配乐 → 字幕。没写的选项沿用上次（记在 out/后期.json）；数字人、配乐的输入和选项都没变的，沿用上次的结果，只重做变了的部分。"""
    d = pdir(a); o = d / 'out'; lay = o / '版面.json'; py = sys.executable; note = []
    if not (o / 'picture.mp4').exists(): sys.exit('✗ 还没渲染\n    Fix：先跑「渲染」')
    memf = o / '后期.json'; mem = json.loads(memf.read_text(encoding='utf-8')) if memf.exists() else {}
    opt = dict(mem.get('选项', {}))
    new = {k: getattr(a, k) for k in ('外观', '老师', '位置', '情绪', '曲名', '曲子', '音量', '不要数字人', '不要配乐', '不要字幕') if getattr(a, k) is not None}
    for group in (('外观', '老师'), ('曲子', '曲名', '情绪')):   # 同一组里写了新的，就不沿用旧的另一项
        if any(k in new for k in group): [opt.pop(k, None) for k in group]
    opt.update(new); opt.setdefault('音量', '-25')
    if not opt.get('外观') and not opt.get('老师'):   # 开工时给了老师档案的，数字人默认用它
        m = re.search(r'老师档案：(\S+?)（', (d / 'TEACHER_INPUT.md').read_text(encoding='utf-8') if (d / 'TEACHER_INPUT.md').exists() else '')
        if m: opt['老师'] = m.group(1)
    mt = lambda f: 指纹(d, f)   # 看内容不看修改时间：重配出来一模一样的音，不算变了
    laydata = json.loads(lay.read_text(encoding='utf-8')) if lay.exists() else {}
    keep = {}

    video = o / 'picture.mp4'
    if not opt.get('不要数字人'):
        sig = {k: opt.get(k) for k in ('外观', '老师', '位置')} | {'版面': laydata.get('数字人'), '画面': mt('out/picture.mp4'), '旁白': mt('build/narration.wav')}
        if mem.get('数字人') == sig and (o / '数字人画面.mp4').exists():
            print('· 数字人和上次一样，沿用 out/数字人画面.mp4')
        else:
            cmd = [py, skill('edu-avatar') / 'scripts/导师.py', 'out/picture.mp4', 'build/narration.wav', '-o', 'out/数字人画面.mp4']
            if lay.exists(): cmd += ['--版面', 'out/版面.json']
            for k in ('外观', '老师', '位置'):
                if opt.get(k): cmd += ['--' + k, opt[k]]
            voice = (json.loads((d / 'lesson.json').read_text(encoding='utf-8')) if (d / 'lesson.json').exists() else {}).get('voice')
            if voice: cmd += ['--声音', voice]   # 没定形象时按配音的男女挑
            run(cmd, d, '加数字人（导师.py）')
        keep['数字人'] = sig; video = o / '数字人画面.mp4'; note.append(f'数字人：{opt.get("老师") or opt.get("外观") or (json.loads((o / "数字人画面.mp4.json").read_text(encoding="utf-8")) if (o / "数字人画面.mp4.json").exists() else {}).get("形象") or "卡通老师"}；叠好数字人的画面 out/数字人画面.mp4')
    else: note.append('数字人：老师不要')

    audio = d / 'build/narration.wav'
    if not opt.get('不要配乐'):
        sig = {k: opt.get(k) for k in ('曲子', '曲名', '情绪', '音量')} | {'旁白': mt('build/narration.wav')}
        if mem.get('配乐') == sig and (o / '混音.wav').exists():
            print('· 配乐和上次一样，沿用 out/混音.wav')
        else:
            cmd = [py, skill('edu-music') / 'scripts/配乐.py', 'build/narration.wav', '-o', 'out/混音.wav', '--音量', opt['音量']]
            for k in ('曲子', '曲名', '情绪'):
                if opt.get(k): cmd += ['--' + k, opt[k]]; break
            run(cmd, d, '配乐（配乐.py）')
        keep['配乐'] = sig; audio = o / '混音.wav'; note.append(f'配乐：{opt.get("曲子") or opt.get("曲名") or opt.get("情绪") or "按旁白挑"}，音量 {opt["音量"]}；混好的声音 out/混音.wav')
    else: note.append('配乐：老师不要')

    cmd = [py, skill('edu-subtitle') / 'scripts/压字幕.py', 'build/timeline.json', str(video.relative_to(d)), str(audio.relative_to(d)), '-o', 'out/成片.mp4', '--逐词', 'build/tts/timing.json']
    if lay.exists(): cmd += ['--版面', 'out/版面.json']
    if opt.get('不要字幕'):
        run(cmd + ['--只要srt'], d, '出字幕文件（不压进画面）')
        run(['ffmpeg', '-v', 'error', '-y', '-i', str(video.relative_to(d)), '-i', str(audio.relative_to(d)), '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
             '-color_range', 'tv', '-c:a', 'aac', '-b:a', '160k', '-shortest', 'out/成片.mp4'], d, '合成成片（不要字幕）')
        (o / '成片.mp4.json').write_text(json.dumps({'由': 'edu 后期（压字幕.py 出字幕文件，老师不要压进画面）'}, ensure_ascii=False), encoding='utf-8'); note.append('字幕：老师不要压进画面，另出 成片.srt')
    else:
        run(cmd, d, '压字幕（压字幕.py）'); note.append('字幕：压进画面，另出 成片.srt')
    memf.write_text(json.dumps({'选项': opt} | keep, ensure_ascii=False, indent=1), encoding='utf-8'); 记下(d, '后期')
    (o / '后期说明.md').write_text('# 后期说明\n\n' + '\n'.join('- ' + n for n in note) + '\n', encoding='utf-8')
    下一步(argparse.Namespace(out=a.out, 平台=None))


def 核对(a):
    d = pdir(a); k = d / '核对'; k.mkdir(exist_ok=True); w = W(a.out)
    for f in (d / 'lesson.json', d / 'BRIEF.md', w / '1_脚本/脚本.md'):
        if f.exists(): shutil.copy(f, k / f.name)
    print(f'核对材料备好了：{k}（台词表 lesson.json、分镜 BRIEF.md、脚本.md）' + (f'；老师的材料在 {w / "附件"}' if (w / '附件').is_dir() else '') + '。'
          f'\n读 {skill("edu-script")}/SKILL.md「核对成片旁白」，在这里写 出处表.md，写好后跑 {EDU} 下一步 "{a.out}"')


def 交付(a):
    r = subprocess.run([sys.executable, HERE / '交付.py', a.out] + (['--课题', a.课题] if a.课题 else []))
    sys.exit(r.returncode)


def 秒数(s):
    try: n = float(s)
    except ValueError: n = 0
    if not 0 < n < float('inf'): raise argparse.ArgumentTypeError(f'「{s}」不是秒数；写数字，如一分钟写 60')
    return n


def 检查(a):
    rows = check(a.out, a.到); bad = 0
    for ok_, what, fix in rows:
        print(('✓ ' if ok_ else '✗ ') + what)
        if not ok_: print('    Fix：' + fix); bad += 1
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('开始'); s.add_argument('话'); s.add_argument('--名'); s.add_argument('--平台'); s.add_argument('--时长', type=秒数); s.add_argument('--附件', nargs='+', action='extend'); s.add_argument('--老师'); s.add_argument('--决策', action='store_true'); s.add_argument('--出')
    s = sp.add_parser('下一步'); s.add_argument('out'); s.add_argument('平台', nargs='?')
    sp.add_parser('拆分').add_argument('out')
    s = sp.add_parser('放行'); s.add_argument('out'); s.add_argument('关', choices=['讲法', '画面']); s.add_argument('平台', nargs='?')
    s = sp.add_parser('配音'); s.add_argument('out'); s.add_argument('平台'); s.add_argument('--时长', type=秒数)
    s = sp.add_parser('预览'); s.add_argument('out'); s.add_argument('平台'); s.add_argument('--at'); s.add_argument('--size'); s.add_argument('--给老师', action='store_true')
    s = sp.add_parser('渲染'); s.add_argument('out'); s.add_argument('平台'); s.add_argument('--fps', default='30'); s.add_argument('--size')
    s = sp.add_parser('后期'); s.add_argument('out'); s.add_argument('平台')
    for k in ('--外观', '--老师', '--位置', '--情绪', '--曲名', '--曲子', '--音量'): s.add_argument(k)   # 没写的沿用上次
    for k in ('数字人', '配乐', '字幕'):
        s.add_argument('--不要' + k, dest='不要' + k, action='store_const', const=True, default=None)
        s.add_argument('--要' + k, dest='不要' + k, action='store_const', const=False, help='上次不要、这次又要')
    s = sp.add_parser('核对'); s.add_argument('out'); s.add_argument('平台')
    s = sp.add_parser('交付'); s.add_argument('out'); s.add_argument('--课题')
    s = sp.add_parser('检查'); s.add_argument('out'); s.add_argument('--到', choices=STEPS, default='核对')
    a = ap.parse_args()
    {'开始': 开始, '下一步': 下一步, '拆分': 拆分, '放行': 放行, '配音': 配音, '预览': 预览, '渲染': 渲染, '后期': 后期, '核对': 核对, '交付': 交付, '检查': 检查}[a.cmd](a)
