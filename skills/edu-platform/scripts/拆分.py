"""把 response.json 拆成每个平台一个目录：<平台>/TEACHER_INPUT.md（这一版「需求」全文，末尾加上封面文案和尺寸）、<平台>/发布.json；
当前目录（或 response.json 旁边）有 assets/ 的，整个复制成 <平台>/assets/，需求里写的素材路径不用改。
用法：python 拆分.py [response.json]（平台目录建在 response.json 旁边）"""
import json, shutil, sys
from pathlib import Path

src = Path(sys.argv[1] if len(sys.argv) > 1 else 'response.json')
data = json.loads(src.read_text(encoding='utf-8'))
SIZE = {'小红书': '1080×1440（3:4）'}   # 封面尺寸，其它平台竖版 1080×1920
assets = next((p for p in (Path.cwd() / 'assets', src.parent / 'assets') if p.is_dir()), None)
for v in data['版本']:
    d = src.parent / v['平台']
    d.mkdir(parents=True, exist_ok=True)
    cover = (v.get('发布') or {}).get('封面') or {}
    tail = f"\n\n## 封面\n\n另做一张封面图：大字「{cover.get('大字', '')}」，副标题「{cover.get('副标题', '')}」，尺寸 {SIZE.get(v['平台'], '1080×1920')}。\n" if cover.get('大字') else '\n'
    (d / 'TEACHER_INPUT.md').write_text(v['需求'].strip() + tail, encoding='utf-8')
    (d / '发布.json').write_text(json.dumps(v.get('发布', {}), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    if assets: shutil.copytree(assets, d / 'assets', dirs_exist_ok=True)
    print(f"{v['平台']}：{d / 'TEACHER_INPUT.md'}、发布.json" + ('、assets/' if assets else ''))
