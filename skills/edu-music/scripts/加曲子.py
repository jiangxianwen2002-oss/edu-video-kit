"""把一首新曲子加进曲库：转码、自动标好用片段、没给情绪就让能听音频的模型判断，写进 曲库.json。默认放老师文件夹 ~/教学视频/我的曲子/（环境变量 EDU_HOME 可改），插件升级不丢；以后配乐.py 按情绪就能挑到它。
用法：python 加曲子.py <曲子.mp3|wav|m4a> [--曲名 名字] [--情绪 轻快|平静|思考|温暖|俏皮] [--署名 "配乐：曲名 - 作者，许可"] [--曲库 目录]
  --情绪 不给：截开头、中间、后段各 25 秒，交给阿里云百炼 qwen3.8-omni-flash 听，三段投票从 5 类里选一个（key：DASHSCOPE_API_KEY 或 ~/.dashscope_key）。
同名的曲子再加一次会覆盖原来那条。"""
import argparse, base64, json, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np, requests

def 配置(键, 默认):
    """各 Skill 调的模型和服务统一写在 模型配置.json（见那个文件的「说明」），没写就用默认。"""
    import json as _json
    here = Path(__file__).resolve().parent
    cands = [os.environ.get('EDU_MODEL_CONFIG')] + [d / '模型配置.json' for d in (Path.cwd(), *Path.cwd().parents, here, *here.parents)]
    for f in cands:
        if f and Path(f).is_file():
            try: return _json.loads(Path(f).read_text(encoding='utf-8')).get(键, 默认)
            except Exception: return 默认
    return 默认

def 百炼key():
    kf = Path(配置('百炼key文件', '~/.dashscope_key')).expanduser()
    return os.environ.get('DASHSCOPE_API_KEY') or (kf.read_text(encoding='utf-8').strip() if kf.exists() else '')

MOODS = ['轻快', '平静', '思考', '温暖', '俏皮']
ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('--曲名', dest='name'); ap.add_argument('--情绪', dest='mood', choices=MOODS)
ap.add_argument('--署名', dest='credit'); ap.add_argument('--曲库', dest='lib', default=str(Path(os.environ.get('EDU_HOME') or Path.home() / '教学视频') / '我的曲子'))   # 老师的曲子放老师的文件夹，插件升级不丢
a = ap.parse_args()
lib = Path(a.lib); lib.mkdir(parents=True, exist_ok=True); idx = lib / '曲库.json'
tracks = json.loads(idx.read_text(encoding='utf-8')) if idx.exists() else []
name = a.name or Path(a.src).stem; dst = lib / f'{name}.mp3'

# 转码：和曲库其它曲子一样，128 kbps 立体声
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', a.src, '-vn', '-ac', '2', '-ar', '44100', '-b:a', '128k', str(dst)], check=True)
# 好用片段：跟整首中位响度差 4 dB 以内算「进入状态」，跳过安静的前奏和收尾
x = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(dst), '-ac', '1', '-ar', '8000', '-f', 's16le', '-'],
                                 capture_output=True, check=True).stdout, np.int16).astype(np.float32) / 32768
sec = len(x) // 8000
if sec < 10: sys.exit('曲子太短（不到 10 秒），不适合做背景音乐')
db = 20 * np.log10(np.sqrt((x[:sec * 8000].reshape(sec, 8000) ** 2).mean(1)) + 1e-9)
ok = db >= np.median(db) - 4
s, e = min(int(np.argmax(ok)), 20), sec - int(np.argmax(ok[::-1]))

mood, how, heard = a.mood, '指定', {}
if not mood:                                   # 截开头、中间、后段各 25 秒给模型听，三段投票
    key = 百炼key()
    if not key: sys.exit('没有百炼 key，听不了这首曲子：请老师从 ' + '、'.join(MOODS) + ' 里挑一个，用 --情绪 指定')
    ask = ('这是一段纯音乐。请认真听，然后只输出一个 JSON：{"速度":"慢/中/快","乐器":"主要乐器","感觉":"一句话描述听感",'
           '"适合":"从 ' + '、'.join(MOODS) + ' 里选一个"}。各类含义：轻快=明快有活力、节奏感强，适合节奏快的短片；平静=舒缓安静、不抢耳，适合慢讲推导；'
           '思考=有悬念或好奇感、留白多，适合提问和探究；温暖=柔和明亮、正向鼓舞，适合总结鼓励；俏皮=滑稽诙谐、跳跃，适合小学和有趣话题。')
    def listen(t0):
        clip = Path(tempfile.mkdtemp(prefix='加曲子_')) / '片段.mp3'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t0), '-t', '25', '-i', str(dst), '-ac', '1', '-ar', '16000', '-b:a', '48k', str(clip)], check=True)
        r = requests.post(配置('百炼地址', 'https://dashscope.aliyuncs.com') + '/compatible-mode/v1/chat/completions', headers={'Authorization': f'Bearer {key}'}, stream=True, timeout=180,
                          json={'model': 配置('听音频模型', 'qwen3.8-omni-flash'), 'stream': True, 'modalities': ['text'], 'messages': [{'role': 'user', 'content': [
                              {'type': 'input_audio', 'input_audio': {'data': 'data:audio/mp3;base64,' + base64.b64encode(clip.read_bytes()).decode(), 'format': 'mp3'}},
                              {'type': 'text', 'text': ask}]}]})
        said = ''
        for line in r.iter_lines():
            if line.startswith(b'data:') and line[5:].strip() != b'[DONE]':
                said += ''.join(c.get('delta', {}).get('content') or '' for c in json.loads(line[5:]).get('choices', []))
            elif line and not line.startswith(b'data:'): sys.exit(f'判断情绪失败：{line[:200].decode(errors="ignore")}，用 --情绪 指定')
        try: return json.loads(said[said.index('{'):said.rindex('}') + 1])
        except ValueError: return {}
    d = len(x) / 8000
    hs = [listen(t0) for t0 in (max(s, min(10, d * 0.1)), max(s, d * 0.45), max(s, min(e, d * 0.8) - 25))]
    votes = [h.get('适合') for h in hs if h.get('适合') in MOODS]
    if not votes: sys.exit('模型没给出 5 类之一，用 --情绪 指定')
    mood = max(MOODS, key=votes.count); how = f'模型听三段投票 {"/".join(votes)}'
    heard = {'听感': hs[1].get('感觉', ''), '乐器': hs[1].get('乐器', '')}

tracks = [t for t in tracks if t['曲名'] != name] + [{'曲名': name, '文件': dst.name, '情绪': mood, '时长': round(len(x) / 8000, 1),
                                                      '开始': s, '结束': e, '署名': a.credit, **heard}]
idx.write_text(json.dumps(tracks, ensure_ascii=False, indent=1), encoding='utf-8')
print(f'已入库：{name}（{mood}，{how}；{len(x) / 8000:.0f} 秒，好用 {s}–{e} 秒）→ {dst}')
