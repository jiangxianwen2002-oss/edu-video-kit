"""画面卡：决策模式第二关给老师看的网页。edu-video 截好的几张图（preview/给老师/t<秒>s.png），每张配上那一刻正在说的旁白（从时间表取，不经过模型）；
有 out/版面.json 的，在图上画出后期要叠的字幕带（填上这句旁白）和数字人圆，免得老师把留给它们的地方看成空白。

用法：python 画面卡.py <平台目录>
写 <平台目录>/画面卡.html，打印一行 JSON：{"画面卡": 网页路径, "图": [截图路径…], "旁白": ["1. 「…」", …]}"""
import html, json, sys
from pathlib import Path


def picture_card(dd):
    dd = Path(dd)
    tl = dd / 'build/timeline.json'
    L = json.loads(tl.read_text(encoding='utf-8')).get('lines', []) if tl.exists() else []
    try: lay = json.loads((dd / 'out/版面.json').read_text(encoding='utf-8'))
    except Exception: lay = {}
    rows = []
    for f in sorted((dd / 'preview/给老师').glob('t*s.png'), key=lambda f: float(f.stem[1:-1])):
        t = float(f.stem[1:-1]); cur = [x for x in L if x.get('start', 0) <= t]
        rows.append((f, t, (cur[-1].get('show') or cur[-1].get('say', '')) if cur else ''))

    def size(f):   # PNG 头里的宽高
        b = f.read_bytes()[16:24]; return int.from_bytes(b[:4], 'big'), int.from_bytes(b[4:], 'big')

    def pct(v, whole): return f'{v / whole * 100:.2f}%'

    def overlay(f, cap):
        W, H = size(f); o = ''
        s = lay.get('字幕')
        if s:
            fs = s.get('字号', 42); top = s.get('顶部y', H * 0.7); left, right = s.get('左', 60), s.get('右', W - 60)
            h = fs * 1.35 * s.get('最多行数', 2) + fs * 0.6
            al = {'左': 'left', '右': 'right'}.get(s.get('对齐'), 'center')
            bg = s.get('底色') or '#00000000'
            o += (f'<div style="position:absolute;left:{pct(left, W)};width:{pct(right - left, W)};top:{pct(top, H)};height:{pct(h, H)};'
                  f'background:{bg};color:{s.get("字色", "#fff")};text-align:{al};font-size:{fs / W * 100:.2f}cqw;line-height:1.35;'
                  f'display:flex;align-items:center;justify-content:{ {"left": "flex-start", "right": "flex-end"}.get(al, "center")};'
                  f'outline:1px dashed #888;padding:0 1%;box-sizing:border-box">{html.escape(cap)}</div>')
        v = lay.get('数字人')
        if v and v.get('圆心'):
            (x, y), r = v['圆心'], v.get('半径', 120)
            o += (f'<div style="position:absolute;left:{pct(x - r, W)};top:{pct(y - r, H)};width:{pct(2 * r, W)};aspect-ratio:1;border-radius:50%;'
                  f'background:{v.get("底色", "#ddd")};border:3px solid {v.get("圈色", "#888")};box-sizing:border-box;display:flex;align-items:center;'
                  f'justify-content:center;font-size:{r / W * 40:.2f}cqw;color:#555">数字人</div>')
        return o

    page = dd / '画面卡.html'
    page.write_text('<!doctype html><meta charset="utf-8"><title>画面卡</title><body style="font-family:sans-serif;margin:24px">'
                    '<p style="color:#666">' + '虚线框是后期会叠上的字幕，圆是数字人老师的位置。' * bool(lay) + '竖屏最下面一截是发布后平台盖账号名和文案的地方，故意留空。</p>' +
                    '<div style="display:flex;gap:16px;flex-wrap:wrap">' + ''.join(
                        f'<figure style="margin:0;width:260px"><div style="position:relative;container-type:inline-size">'
                        f'<img src="{f.relative_to(dd)}" style="width:100%;display:block;border-radius:8px">{overlay(f, cap)}</div>'
                        f'<figcaption style="font-size:15px;line-height:1.5;margin-top:6px">{html.escape(cap)}</figcaption></figure>' for f, t, cap in rows) + '</div>', encoding='utf-8')
    return '\n'.join(f'{i}. 「{cap}」' for i, (f, t, cap) in enumerate(rows, 1)), [str(f) for f, t, cap in rows], str(page)


if __name__ == '__main__':
    if len(sys.argv) != 2: sys.exit(__doc__)
    lines, imgs, page = picture_card(sys.argv[1])
    if not imgs: sys.exit(f'{sys.argv[1]}/preview/给老师/ 里没有截图（t<秒>s.png）')
    print(json.dumps({'画面卡': page, '图': imgs, '旁白': lines.splitlines()}, ensure_ascii=False))
