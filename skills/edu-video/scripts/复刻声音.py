"""复刻老师的声音（阿里云百炼 CosyVoice 声音复刻），把音色编号写进老师档案。每位老师只做一次。
用法：python 复刻声音.py <老师档案目录> [--录音 录音.wav] [--模型 cosyvoice-v3.5-plus]
  录音默认是档案目录里的 录音.wav / 录音.mp3 / 录音.m4a：10–20 秒、只有老师一个人清楚地朗读，没有背景音乐和杂音（最长 60 秒、10 MB 以内、采样率不低于 16 kHz）。
  key：环境变量 DASHSCOPE_API_KEY，没有就读 ~/.dashscope_key（北京地域）。
结果写进 <档案目录>/档案.json 的「声音」：{"音色": 音色编号, "模型": 合成要用的模型}。音色只能配它复刻时的模型用。"""
import argparse, base64, json, os, sys, time
from pathlib import Path
import requests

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

URL = 配置('百炼地址', 'https://dashscope.aliyuncs.com') + '/api/v1/services/audio/tts/customization'
MIME = {'.wav': 'audio/wav', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4'}

ap = argparse.ArgumentParser()
ap.add_argument('dir'); ap.add_argument('--录音', dest='audio'); ap.add_argument('--模型', dest='model', default=配置('声音复刻模型', 'cosyvoice-v3.5-plus'))
a = ap.parse_args()
d = Path(a.dir); prof = d / '档案.json'
P = json.loads(prof.read_text(encoding='utf-8')) if prof.exists() else {'名字': d.name}
audio = Path(a.audio) if a.audio else next((d / f'录音{s}' for s in MIME if (d / f'录音{s}').exists()), None)
if not audio or not audio.exists(): sys.exit(f'找不到录音：在 {d} 里放 录音.wav（或 .mp3 / .m4a），或用 --录音 指定')
key = 百炼key()
H = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}

def call(inp):
    r = requests.post(URL, headers=H, json={'model': 'voice-enrollment', 'input': inp}, timeout=60).json()
    if 'output' not in r: sys.exit(f'声音复刻失败：{r.get("code")} {r.get("message")}')
    return r['output']

data = f'data:{MIME[audio.suffix.lower()]};base64,' + base64.b64encode(audio.read_bytes()).decode()
prefix = ''.join(c for c in d.name if c.isascii() and c.isalnum())[:10] or 'teacher'   # 只能用英文字母和数字
vid = call({'action': 'create_voice', 'target_model': a.model, 'prefix': prefix, 'audio': data, 'language_hints': ['zh']})['voice_id']
for _ in range(60):                                   # 复刻要审核、处理一会儿：DEPLOYING → OK
    st = call({'action': 'query_voice', 'voice_id': vid}).get('status')
    if st == 'OK': break
    if st != 'DEPLOYING': sys.exit(f'声音复刻没通过（{st}）：换一段更清楚、没有杂音的录音再试')
    time.sleep(2)
else: sys.exit(f'声音复刻超时，音色 {vid} 还在处理，稍后重跑')
P['声音'] = {'音色': vid, '模型': a.model}
prof.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding='utf-8')
print(f'复刻完成：{P.get("名字", d.name)} 的音色 {vid}（{a.model}），已写进 {prof}')
