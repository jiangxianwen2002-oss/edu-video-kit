"""照片 + 旁白 → 老师本人说话的视频（阿里云百炼 声动人像 VideoRetalk，只在北京地域；每秒 0.08 元，送 1800 秒）。
用法：python 真人.py <照片> <旁白.wav> -o <说话.mp4> [--缓存 目录] [--脸 x,y,宽,高]
  --脸：照片里老师脸的位置（像素），由看过照片的 agent 给（老师档案「数字人」里的「脸」）；会另写 <说话.mp4>.脸.json 给 导师.py 用。
  key：环境变量 DASHSCOPE_API_KEY，没有就读 ~/.dashscope_key。
VideoRetalk 给一段人物视频换口型：先用照片做一段 5 秒、带轻微呼吸起伏的底片，接口按旁白长度把底片来回循环、改口型。
一次音频最长 120 秒，更长的在停顿处切开分别生成再接起来。生成过的按「照片 + 这段声音」存进缓存，重跑不再花钱。
输出：和旁白一样长的说话视频（无声）。"""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile, time, wave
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

API, MODEL, MAXLEN = 配置('百炼地址', 'https://dashscope.aliyuncs.com') + '/api/v1', 配置('照片数字人模型', 'videoretalk'), 110.0
ap = argparse.ArgumentParser()
ap.add_argument('photo'); ap.add_argument('audio'); ap.add_argument('-o', '--out', required=True); ap.add_argument('--缓存', dest='cache')
ap.add_argument('--脸', dest='face', help='照片里老师脸的位置 x,y,宽,高（像素，从发际线到下巴、两耳之间），由看过照片的 agent 给；不给就取照片正中')
a = ap.parse_args()
key = 百炼key()
if not key: sys.exit('没有百炼 key：设环境变量 DASHSCOPE_API_KEY，或按本 Skill 的 模型配置.json 放好 key 文件（北京地域）')
H = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json', 'X-DashScope-OssResourceResolve': 'enable'}
tmp = Path(tempfile.mkdtemp(prefix='真人_')); cache = Path(a.cache) if a.cache else tmp; cache.mkdir(parents=True, exist_ok=True)

def upload(path):
    """上传到百炼的临时存储（免费、48 小时有效），换一个 oss:// 地址；文件和模型绑定。"""
    p = requests.get(f'{API}/uploads', params={'action': 'getPolicy', 'model': MODEL}, headers=H, timeout=30).json()['data']
    k = f"{p['upload_dir']}/{Path(path).name}"
    r = requests.post(p['upload_host'], files={'OSSAccessKeyId': (None, p['oss_access_key_id']), 'Signature': (None, p['signature']),
        'policy': (None, p['policy']), 'x-oss-object-acl': (None, p['x_oss_object_acl']), 'x-oss-forbid-overwrite': (None, p['x_oss_forbid_overwrite']),
        'key': (None, k), 'success_action_status': (None, '200'), 'file': (Path(path).name, open(path, 'rb'))}, timeout=300)
    r.raise_for_status(); return f'oss://{k}'

# ---------- 脸的位置：照片里是不是只有老师一张正脸、脸在哪，由看过照片的 agent 判断后用 --脸 给 ----------
def face_box():
    try:
        p = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', a.photo], capture_output=True, text=True, check=True)
        w, h = map(int, p.stdout.strip().split(','))
    except Exception: sys.exit(f'照片打不开：{a.photo}')
    if not a.face: return None, w, h
    try: fx, fy, fw, fh = map(float, re.split(r'[,，\s]+', a.face.strip()))
    except ValueError: sys.exit(f'--脸 要写成 x,y,宽,高：{a.face}')
    if fw < min(w, h) * 0.08: sys.exit('照片里的脸太小（要正脸、清楚、头和肩膀在画面中间）')
    fx, fy = min(max(fx, 0), w - 1), min(max(fy, 0), h - 1); fw, fh = min(fw, w - fx), min(fh, h - fy)
    return (fx, fy, fw, fh), w, h
fb, W, Hh = face_box()

# ---------- 底片：照片取正方形（以脸为中心）、放到 1024，5 秒轻微呼吸（缩放 1.00–1.02） ----------
ph = hashlib.sha1(Path(a.photo).read_bytes()).hexdigest()[:16]   # 缓存按照片算（脸框差一两个百分点看不出来，不为它重新花钱生成）
side = min(W, Hh); cx0, cy0 = (W - side) / 2, (Hh - side) / 2
if fb:
    fx, fy, fw, fh = fb
    cx0, cy0 = int(min(max(fx + fw / 2 - side / 2, 0), W - side)), int(min(max(fy + fh / 2 - side * 0.4, 0), Hh - side))
crop = f'crop={side}:{side}:{int(cx0)}:{int(cy0)}'
# 脸在说话视频里的位置（占画面的比例），交给 导师.py 按脸取头肩
face_note = Path(a.out + '.脸.json')
if fb: face_note.write_text(json.dumps([(fx - cx0) / side, (fy - cy0) / side, fw / side, fh / side]), encoding='utf-8')
else: face_note.unlink(missing_ok=True)
base = cache / f'底片_{ph}.mp4'
if not base.exists():
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-i', a.photo, '-vf',
                    crop + ",scale=1024:1024,zoompan=z='1.01+0.01*sin(2*PI*on/125)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1024x1024:fps=25",
                    '-t', '5', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', str(base)], check=True)

# ---------- 旁白超过 110 秒的，在停顿处切开 ----------
SR = 16000
pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', a.audio, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout
x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768; D = len(x) / SR
rms = np.sqrt(np.mean(x[: len(x) // 160 * 160].reshape(-1, 160) ** 2, axis=1))      # 每 10 毫秒
cuts, s = [0.0], 0.0
while D - s > MAXLEN:
    lo, hi = int((s + 60) * 100), int((s + MAXLEN) * 100)
    s = (lo + int(np.argmin(np.convolve(rms, np.ones(30) / 30, mode='same')[lo:hi]))) / 100; cuts.append(s)
cuts.append(D)
segs = []
for i, (t0, t1) in enumerate(zip(cuts, cuts[1:])):
    w = tmp / f'段{i}.wav'
    with wave.open(str(w), 'wb') as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR); f.writeframes((x[int(t0 * SR):int(t1 * SR)] * 32767).astype(np.int16).tobytes())
    h = hashlib.sha1(Path(a.photo).read_bytes() + w.read_bytes()).hexdigest()[:16]
    segs.append({'d': t1 - t0, 'wav': w, 'mp4': cache / f'{MODEL}_{h}.mp4'})

# ---------- 提交、等待（同时只跑 1 个任务，其余排队） ----------
todo = [g for g in segs if not g['mp4'].exists()]
if todo:
    vid = upload(base)
    for g in todo:
        r = requests.post(f'{API}/services/aigc/image2video/video-synthesis', headers={**H, 'X-DashScope-Async': 'enable'}, timeout=60,
                          json={'model': MODEL, 'input': {'video_url': vid, 'audio_url': upload(g['wav'])}, 'parameters': {'video_extension': True}}).json()
        if 'output' not in r: sys.exit(f'提交失败：{r.get("code")} {r.get("message")}')
        g['task'] = r['output']['task_id']
    print(f'已提交 {len(todo)} 段……', flush=True)
    while any('task' in g for g in todo):
        time.sleep(10)
        for g in [g for g in todo if 'task' in g]:
            o = requests.get(f'{API}/tasks/{g["task"]}', headers=H, timeout=30).json()['output']
            if o['task_status'] == 'SUCCEEDED':
                g['mp4'].write_bytes(requests.get(o['video_url'], timeout=300).content); del g['task']
            elif o['task_status'] in ('FAILED', 'CANCELED', 'UNKNOWN'):
                sys.exit(f'第 {segs.index(g) + 1} 段生成失败：{o.get("code")} {o.get("message")}')

# ---------- 接起来，每段对齐到它在旁白里的时长 ----------
parts = []
for i, g in enumerate(segs):
    p = tmp / f'接{i}.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(g['mp4']), '-vf', f'fps=25,tpad=stop_mode=clone:stop_duration={g["d"]}', '-t', f'{g["d"]:.3f}',
                    '-an', '-c:v', 'libx264', '-crf', '16', '-pix_fmt', 'yuv420p', str(p)], check=True)
    parts.append(p)
(tmp / '清单.txt').write_text(''.join(f"file '{p}'\n" for p in parts), encoding='utf-8')
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(tmp / '清单.txt'), '-c', 'copy', a.out], check=True)
print(f'说话视频：{a.out}（{len(segs)} 段，{D:.1f} 秒）')
