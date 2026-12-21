"""自检：看这台电脑能不能出片。逐项打印 ✓ / ✗ / 提示，✗ 的后面写怎么补。
用法：uv run --project <本仓库> python <本仓库>/自检.py     （uv 第一次会自动装好 Python 和 Python 包）"""
import importlib, importlib.util, json, os, platform, shutil, subprocess, sys, tempfile
from pathlib import Path
# Windows 管道可能默认使用 GBK，无法输出 ✓ / ✗。同时统一后续 Python 子进程的编码。
if __name__ == '__main__' and sys.platform == 'win32':
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    os.environ['PYTHONUTF8'] = '1'
    os.environ['PYTHONIOENCODING'] = 'utf-8'


ROOT = Path(__file__).resolve().parent
SYS = platform.system()
SYNC = f'uv sync --project "{ROOT}"'
def soft(name):   # 装 ffmpeg / Node 的办法：能直接装的给命令，要密码或要先装别的给官网
    if SYS == 'Windows': return {'ffmpeg': 'winget install Gyan.FFmpeg', 'node': 'winget install OpenJS.NodeJS.LTS'}[name]
    if SYS == 'Darwin':
        if shutil.which('brew'): return f'brew install {name}'
        return {'ffmpeg': '没有 Homebrew，由 agent 用 uv 装（不用老师动手）：uv tool install static-ffmpeg，再运行 static_ffmpeg_paths（会下载并打印 ffmpeg、ffprobe 的位置），把这两个文件链接进 ~/.local/bin',
                'node': '没有 Homebrew，由 agent 到 https://nodejs.org/dist/latest-v22.x/ 下载 macOS 的 .pkg 安装包并打开，请老师照提示点「继续」装完'}[name]
    return {'ffmpeg': 'sudo apt install ffmpeg', 'node': 'sudo apt install nodejs npm'}[name]
bad = []

def ok(msg): print(f'  ✓ {msg}')
def no(msg, fix): print(f'  ✗ {msg}\n      → {fix}'); bad.append(msg)
def tip(msg): print(f'  · {msg}')

print('Python 和包')
if sys.version_info >= (3, 10): ok(f'Python {sys.version.split()[0]}')
else: no(f'Python {sys.version.split()[0]} 太旧', f'用 uv 跑本脚本：uv run --project "{ROOT}" python "{ROOT}/自检.py"')
for mod, pip in [('edge_tts', 'edge-tts'), ('numpy', 'numpy'), ('PIL', 'Pillow'), ('pypinyin', 'pypinyin'), ('requests', 'requests'),
                 ('mcp', 'mcp'), ('pydantic', 'pydantic'), ('jieba', 'jieba')]:
    try: importlib.import_module(mod); ok(pip)
    except Exception as e: no(f'{pip} 没装好（{type(e).__name__}）', SYNC)

print('命令行工具')
for t in ('ffmpeg', 'ffprobe', 'node'):
    if shutil.which(t): ok(t)
    else: no(f'没有 {t}', soft('node' if t == 'node' else 'ffmpeg'))

print('浏览器（截图和逐帧渲染用）')
probe = ROOT / '.自检_浏览器.mjs'
probe.write_text("""import { chromium } from 'playwright';
for (const channel of [undefined, 'chrome', 'msedge']) {
  try { const b = await chromium.launch(channel ? { channel } : {}); console.log(channel || 'playwright 自带的 Chromium', b.version()); await b.close(); process.exit(0); } catch (e) {}
}
console.log('NONE'); process.exit(1);
""", encoding='utf-8')
try:
    r = subprocess.run(['node', str(probe)], capture_output=True, encoding='utf-8', errors='replace', timeout=90)
    out = (r.stdout or r.stderr).strip().splitlines()
    if r.returncode == 0: ok({'chrome': '用电脑上的 Chrome', 'msedge': '用电脑上的 Edge'}.get(out[-1].split()[0], out[-1].rsplit(' ', 1)[0]) + f'（{out[-1].split()[-1]}）')
    elif 'Cannot find' in (r.stderr or '') or 'ERR_MODULE_NOT_FOUND' in (r.stderr or ''): no('Node 包没装', f'npm install --prefix "{ROOT}"（约 10 秒）')
    else: no('找不到能用的浏览器', '请老师装 Google Chrome 或 Microsoft Edge（官网下载，像装普通软件一样）')
except Exception as e: no(f'浏览器检查没跑起来（{e}）', '先装好 Node：' + soft('node'))
finally: probe.unlink(missing_ok=True)

print('配音（edge-tts，要联网）')
if importlib.util.find_spec('edge_tts') is None: tip('edge-tts 还没装，装好依赖后再查')
else:
  try:
    d = Path(tempfile.mkdtemp())
    r = subprocess.run([sys.executable, '-m', 'edge_tts', '--voice', 'zh-CN-XiaoxiaoNeural', '--text', '你好', '--write-media', str(d / 'a.mp3')], capture_output=True, encoding='utf-8', errors='replace', timeout=60)
    if r.returncode == 0 and (d / 'a.mp3').stat().st_size > 1000: ok('能配音')
    else: no('配音连不上', '检查网络（配音用的是微软的在线朗读服务）；网络没问题的，多半是 agent 限制了联网（有的 agent 默认不让命令联网，如 Codex 的沙箱），请在它的设置里允许联网')
  except Exception as e: no(f'配音连不上（{type(e).__name__}）', '检查网络（配音用的是微软的在线朗读服务）；网络没问题的，多半是 agent 限制了联网（有的 agent 默认不让命令联网，如 Codex 的沙箱），请在它的设置里允许联网')

print('课标核查资料库')
try:
    sys.path.insert(0, str(ROOT / 'mcp/curriculum'))
    from 资料库 import 资料库
    K = 资料库(os.environ.get('CURRICULUM_DB', str(ROOT / 'mcp/curriculum/资料库')))
    ok(f'{K.count():,} 条资料')
except Exception as e: no(f'资料库打不开（{e}）', '重新下载本仓库的 mcp/curriculum/资料库/')

print('可选')
try:
    cfg = json.loads((ROOT / '模型配置.json').read_text(encoding='utf-8'))
    kf = Path(cfg.get('百炼key文件', '~/.dashscope_key')).expanduser()
    if os.environ.get('DASHSCOPE_API_KEY') or kf.exists(): tip('有百炼 key：课标语义检索、复刻老师声音、照片数字人、给新曲子自动标情绪都能用')
    else: tip(f'没有百炼 key（不影响出片）：要用老师本人的声音、照片数字人、课标语义检索时，请老师把 key 发在对话里，存进 {kf}（只本人可读）')
except Exception: pass

print()
print('全部通过，可以出片。' if not bad else f'有 {len(bad)} 项要补，补好后再跑一次：uv run --project "{ROOT}" python "{ROOT}/自检.py"')
sys.exit(1 if bad else 0)
