"""配乐：从曲库按情绪挑一首（或用老师给的音乐），剪到片长、淡入淡出，旁白一响配乐压低，整体响度统一。
做法学自 short-video-maker（MIT）：曲库每首标好情绪和好用的片段，按情绪在类里挑一首，从好用片段里开始放。
用法：python 配乐.py <旁白.wav> -o <混音.wav> [--情绪 轻快|平静|思考|温暖|俏皮] [--曲名 曲名] [--曲子 老师的音乐] [--音量 -25]
  --情绪：在这一类里挑一首（同一段旁白每次挑的一样，不同的片挑的不同）；--曲名：直接指定曲库里的一首；--曲子：老师自己的音乐。
  --音量：配乐本身的响度（LUFS），默认 -25；旁白统一到 -16。旁白响时配乐再压低约 6 dB，停顿时回来。
输出：混音.wav。曲库用到的素材和许可写在本 skill 的 NOTICE.md。"""
import argparse, hashlib, json, os, subprocess, sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / 'assets/曲库'
MINE = Path(os.environ.get('EDU_HOME') or Path.home() / '教学视频') / '我的曲子'   # 老师加的曲子（加曲子.py 放这里），和自带曲库一起挑
TRACKS = [dict(t, 目录=d) for d in (LIB, MINE) if (d / '曲库.json').exists() for t in json.loads((d / '曲库.json').read_text(encoding='utf-8'))]
ap = argparse.ArgumentParser()
ap.add_argument('voice'); ap.add_argument('-o', '--out', required=True)
ap.add_argument('--情绪', dest='mood', choices=['轻快', '平静', '思考', '温暖', '俏皮'], default='轻快')
ap.add_argument('--曲名', dest='name'); ap.add_argument('--曲子', dest='track')
ap.add_argument('--音量', dest='lufs', type=float, default=-25)
a = ap.parse_args()
dur = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', a.voice]).decode())
seed = int(hashlib.sha1(Path(a.voice).read_bytes()).hexdigest()[:8], 16)

if a.track:
    src, start, name, credit = a.track, 0.0, f'老师的音乐 {Path(a.track).name}', None
else:
    pool = [t for t in TRACKS if t['曲名'] == a.name] if a.name else [t for t in TRACKS if t['情绪'] == a.mood]
    if not pool: sys.exit(f'曲库里没有「{a.name or a.mood}」的曲子：换一种情绪，或用 加曲子.py 补')
    t = pool[seed % len(pool)]
    room = max(0, int(t['结束'] - t['开始'] - dur))                    # 好用片段比片长多出来的部分里挑个起点
    start = t['开始'] + (seed // 7 % (room // 2 + 1) if room else 0)
    src, name, credit = str(t['目录'] / t['文件']), f'{t["曲名"]}（{t["情绪"]}，从 {start} 秒放）', t['署名']
# 配乐：从起点放、短了循环、剪到片长、淡入 1.5 秒淡出 2 秒、统一到 --音量；旁白统一到 -16 并触发压低配乐；混好再统一一次响度
fc = (f'[0:a]aformat=sample_rates=48000:channel_layouts=stereo,loudnorm=I=-16:TP=-1.5,asplit=2[v][sc];'
      f'[1:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{dur},asetpts=N/SR/TB,'
      f'afade=t=in:d=1.5,afade=t=out:st={max(0, dur - 2)}:d=2,loudnorm=I={a.lufs}[m];'
      '[m][sc]sidechaincompress=threshold=0.05:ratio=3:attack=30:release=500[duck];'
      '[v][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,'
      f'aresample=48000,asetpts=N/SR/TB,apad,atrim=0:{dur}[out]')   # loudnorm 会把时间戳往后挪，用 -t 截会少一截尾巴：归零、补齐、按片长截
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', a.voice, '-stream_loop', '-1', '-ss', str(start), '-i', src, '-filter_complex', fc,
                '-map', '[out]', '-ar', '48000', a.out], check=True)
print(f'混音：{a.out}（配乐：{name}，{dur:.1f} 秒）')
