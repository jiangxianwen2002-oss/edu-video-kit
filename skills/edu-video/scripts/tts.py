"""Narration with edge-tts: one clip per line, measured speech extent, word timings, cached.

usage: python tts.py LINES.json OUT_DIR [--only id1,id2]

LINES.json:
{
  "voice": "en-US-AndrewNeural",          # default voice (e.g. zh-CN-XiaoxiaoNeural for Mandarin)
  "rate": "-6%",                           # default speaking rate
  "lines": [
    {"id": "l01", "say": "Half the Moon is always lit.", "show": "Half the Moon is always lit."},
    {"id": "l02", "say": "Fifteen percent off.", "show": "15% off", "rate": "-12%"}
  ]
}
"say" is what the voice speaks (numbers spelled out), "show" is the subtitle text (defaults to "say").
"voice" may also be a teacher profile folder (e.g. "老师档案/王老师") whose 档案.json holds a cloned voice made by
复刻声音.py; those lines are synthesized with Alibaba Cloud CosyVoice instead of edge-tts (word timings from its word_timestamp_enabled).
"lang" (yue / en / zh, optional) tells a cloned voice which language to speak; without it the language is read from the whole script.

Writes OUT_DIR/<id>.wav (48 kHz mono) and OUT_DIR/timing.json with, per line: duration, speech onset/offset
inside the clip (measured from energy), and word boundaries shifted onto the measured onset.
Place each line at a film time `at`; speech then starts at at + onset.
"""
import asyncio, json, subprocess, sys, wave
from pathlib import Path
import numpy as np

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
import os

SR = 48000

def 语速(r):
    """语速写成 0、-5、"5"、"+5%" 都行，统一成 edge-tts 要的 "+5%"。"""
    if r is None or str(r).strip() == "": return "+0%"
    try: return f"{round(float(str(r).strip().rstrip('%'))):+d}%"
    except ValueError: sys.exit(f"语速「{r}」看不懂：写成 +0%、-5% 这种（或直接写数字 0、-5）")

async def synth(text, voice, rate, mp3):
    import edge_tts
    com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    words = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] in ("WordBoundary", "SentenceBoundary"):
                words.append({"w": ch["text"], "t0": ch["offset"] / 1e7, "t1": (ch["offset"] + ch["duration"]) / 1e7})
    return words

def teacher(voice, base):
    """voice may be a teacher profile folder (老师档案/<名字>) whose 档案.json has a cloned voice: {"声音": {"音色", "模型"}}."""
    for d in (Path(voice), base / voice):
        if (d / "档案.json").exists():
            s = json.loads((d / "档案.json").read_text(encoding="utf-8")).get("声音")
            if not s: sys.exit(f"{d}/档案.json has no 声音: run 复刻声音.py first")
            return s
    return None

粤语字 = set("嘅咗喺嗰冇佢哋啲嚟咁唔嘢畀噉")

def 语种(cfg):
    """复刻的老师声音要告诉服务讲哪种话，不然粤语稿会念成普通话。lines.json 写了 lang（yue / en / zh）就用它，没写就看整篇台词。"""
    if cfg.get("lang"): return cfg["lang"]
    t = "".join(ln["say"] for ln in cfg["lines"]); 汉字 = sum("\u4e00" <= c <= "\u9fff" for c in t)
    if sum(c in 粤语字 for c in t) >= 3: return "yue"
    return "en" if 汉字 < sum(c.isascii() and c.isalpha() for c in t) / 5 else "zh"

async def synth_cosyvoice(text, prof, rate, mp3, lang="zh"):
    """Alibaba Cloud Model Studio CosyVoice over WebSocket (Beijing). Key: $DASHSCOPE_API_KEY or ~/.dashscope_key."""
    import os, uuid, aiohttp
    key = 百炼key()
    if not key: sys.exit("没有百炼 key：设环境变量 DASHSCOPE_API_KEY，或按本 Skill 的 模型配置.json 放好 key 文件")
    tid = str(uuid.uuid4()); hdr = {"action": "run-task", "task_id": tid, "streaming": "duplex"}
    speed = min(2.0, max(0.5, 1 + float(rate.strip("%") or 0) / 100))      # edge-style "+6%" -> 1.06
    async with aiohttp.ClientSession() as s, s.ws_connect(配置("百炼地址", "https://dashscope.aliyuncs.com").replace("https://", "wss://") + "/api-ws/v1/inference",
                                                          headers={"Authorization": f"bearer {key}"}) as ws:
        await ws.send_json({"header": hdr, "payload": {"task_group": "audio", "task": "tts", "function": "SpeechSynthesizer",
            "model": prof["模型"], "parameters": {"text_type": "PlainText", "voice": prof["音色"], "format": "mp3",
            "sample_rate": 48000, "bit_rate": 128, "rate": speed, "word_timestamp_enabled": True,
            **({} if lang == "zh" else {"language_hints": [lang]})}, "input": {}}})
        sent = {}                                  # 每个句子最新的逐字时间（服务边合成边补全，后到的覆盖先到的）
        with open(mp3, "wb") as f:
            async for m in ws:
                if m.type == aiohttp.WSMsgType.BINARY: f.write(m.data); continue
                msg = json.loads(m.data); ev = msg["header"]
                st = ((msg.get("payload") or {}).get("output") or {}).get("sentence") or {}
                if st.get("words"): sent[st.get("index", 0)] = st["words"]
                if ev.get("event") == "task-started":
                    for act, inp in (("continue-task", {"text": text}), ("finish-task", {})):
                        await ws.send_json({"header": {**hdr, "action": act}, "payload": {"input": inp}})
                elif ev.get("event") == "task-finished": break
                elif ev.get("event") == "task-failed": raise RuntimeError(ev.get("error_message"))
    return [{"w": w["text"], "t0": w["begin_time"] / 1000, "t1": w["end_time"] / 1000}
            for k in sorted(sent) for w in sent[k] if w["text"].strip() and w["text"] not in "，。！？；：、,.!?;:"]

def load(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768

def main():
    if len(sys.argv) < 3: sys.exit(__doc__)
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else set()
    res = {"由": "edu-video/tts.py", "voice": cfg.get("voice"), "rate": cfg.get("rate"), "lines": []}   # 「由」：交付前的检查靠它认出是本 skill 配的音
    lang = 语种(cfg)
    for ln in cfg["lines"]:
        say = ln["say"]; voice = ln.get("voice", cfg.get("voice", 配置("默认配音音色", "zh-CN-XiaoxiaoNeural"))); rate = 语速(ln.get("rate", cfg.get("rate")))
        mp3, wav, meta = out / f"{ln['id']}.mp3", out / f"{ln['id']}.wav", out / f"{ln['id']}.json"
        prof = teacher(voice, Path(sys.argv[1]).resolve().parent)
        key = {"say": say, "voice": voice, "rate": rate, **({"lang": lang} if prof and lang != "zh" else {})}
        cached = meta.exists() and wav.exists() and json.loads(meta.read_text(encoding="utf-8")).get("key") == key
        if not cached or ln["id"] in only:
            for attempt in range(3):                       # the service occasionally drops a request
                try:
                    words = asyncio.run(synth_cosyvoice(say, prof, rate, mp3, lang) if prof else synth(say, voice, rate, mp3)); break
                except Exception as e:
                    if attempt == 2: raise
                    print("retry", ln["id"], e)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR), str(wav)], check=True)
            meta.write_text(json.dumps({"key": key, "words": words}, ensure_ascii=False), encoding="utf-8")
        words = json.loads(meta.read_text(encoding="utf-8"))["words"]
        a = load(wav)
        # speech extent: 10 ms RMS frames above (peak frame - 38 dB)
        fr = a[: len(a) // 480 * 480].reshape(-1, 480); db = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)
        on = np.flatnonzero(db > db.max() - 38)
        onset, offset = (on[0] * 0.01, (on[-1] + 1) * 0.01) if len(on) else (0.0, len(a) / SR)
        # edge-tts word offsets run ~40-55 ms early: shift them so the first word starts at the measured onset
        if words:
            d = onset - words[0]["t0"]
            words = [{**w, "t0": round(w["t0"] + d, 3), "t1": round(w["t1"] + d, 3)} for w in words]
        res["lines"].append({"id": ln["id"], "say": say, "show": ln.get("show", say), "voice": voice, "rate": rate,
                             "wav": str(wav), "duration": round(len(a) / SR, 3), "onset": round(onset, 3),
                             "offset": round(offset, 3), "words": words})
        print(f"{ln['id']:6s} {len(a) / SR:6.2f} s  speech {onset:5.2f}-{offset:5.2f}  {(str(len(say.split())) + ' words') if voice[:2] != 'zh' else (str(len(say)) + ' chars')}  {voice} {rate}")
    (out / "timing.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

if __name__ == "__main__":
    main()
