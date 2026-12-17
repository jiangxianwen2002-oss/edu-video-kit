"""按描述生成一位虚构老师的真人照片（阿里云百炼 通义千问图像 qwen-image-3.0-pro），存进老师档案。每位虚构老师只做一次，以后都是同一张脸。
用法：python 生成形象.py <老师档案目录> "<长相描述>" [--性别 女|男]
  描述写长相和穿着，比如「四十岁左右的中学数学女老师，短发，戴细框眼镜，米色针织开衫配白衬衫，表情亲切」。
  脚本会补上对口型需要的拍法：正面头肩照、正视镜头、干净浅色背景、真实摄影。
  key：环境变量 DASHSCOPE_API_KEY，没有就读 ~/.dashscope_key（北京地域）。
结果：<档案目录>/照片.jpg；档案.json 的「数字人」写成 {"照片": "照片.jpg", "生成描述": 描述}，之后和老师本人照片一样用。"""
import argparse, io, json, os, sys
from pathlib import Path
import requests
from PIL import Image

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

ap = argparse.ArgumentParser()
ap.add_argument('dir'); ap.add_argument('desc'); ap.add_argument('--性别', dest='gender')
a = ap.parse_args()
d = Path(a.dir); d.mkdir(parents=True, exist_ok=True); prof = d / '档案.json'
P = json.loads(prof.read_text(encoding='utf-8')) if prof.exists() else {'名字': d.name}
key = 百炼key()
prompt = a.desc.rstrip('。') + '。正面头肩照，正视镜头，头部和肩膀在画面中央，干净的浅色纯色背景，柔和自然光，真实摄影风格。'
r = requests.post(配置('百炼地址', 'https://dashscope.aliyuncs.com') + '/api/v1/services/aigc/multimodal-generation/generation', timeout=180,
                  headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
                  json={'model': 配置('生成老师照片模型', 'qwen-image-3.0-pro'), 'input': {'messages': [{'role': 'user', 'content': [{'text': prompt}]}]},
                        'parameters': {'size': '1024*1024', 'n': 1, 'watermark': False, 'prompt_extend': False}}).json()
try: url = r['output']['choices'][0]['message']['content'][0]['image']
except (KeyError, IndexError): sys.exit(f'生成失败：{r.get("code")} {r.get("message")}')
Image.open(io.BytesIO(requests.get(url, timeout=120).content)).convert('RGB').save(d / '照片.jpg', quality=92)
P['数字人'] = {'照片': '照片.jpg', '生成描述': a.desc}
if a.gender: P['性别'] = a.gender
prof.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding='utf-8')
print(f'生成完成：{d / "照片.jpg"}（1024×1024），已写进 {prof}；看一眼照片，不满意就改描述重跑')
