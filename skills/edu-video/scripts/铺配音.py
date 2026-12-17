"""把逐句配音按计划时刻铺到一条和片长等长的旁白轨上，同时写出全片唯一的时间表。

用法：python 铺配音.py lesson.json build/tts/timing.json --dur 40 --out build

lesson.json 里每句给 id 和计划开始时刻 at（秒，可省略）：
  {"lines": [{"id": "l1", "at": 0.3, "say": "...", "show": "..."}, ...]}
规则：每句从 max(计划 at, 上一句说完 + 0.25 秒) 开始，句子之间不会重叠；
时刻按 tts.py 实测的发声起止算（at + onset 才是真正开口的时刻）。

输出：
  build/timeline.json  每句 {id, show, at, start, end}：start/end 是真正开口和说完的秒数，画面和字幕都按它走
  build/narration.wav  48 kHz 单声道，长度正好等于 --dur
如果最后一句在片尾之后才说完，会打印提醒并以非 0 退出，请调整 at 或片长。
旁白偏满（说话时间超过全片 75%，或全片平均每秒超过 3.3 字）也会打印提醒并以非 0 退出：学生跟不上，请删句子或缩短句子（片长没定死的，也可以加长片长）。
"""
import argparse, json, re, sys, wave
from pathlib import Path
import numpy as np

SR = 48000
MAX_SPEAK, MAX_CPS = 0.75, 3.3   # 和交付说明标红的线一致
ap = argparse.ArgumentParser()
ap.add_argument("lesson"); ap.add_argument("timing"); ap.add_argument("--dur", type=float, required=True)
ap.add_argument("--out", default="build"); ap.add_argument("--gap", type=float, default=0.25)
a = ap.parse_args()

plan = {l["id"]: l for l in json.loads(Path(a.lesson).read_text(encoding="utf-8"))["lines"]}
tim = json.loads(Path(a.timing).read_text(encoding="utf-8"))["lines"]
track = np.zeros(int(round(a.dur * SR)), np.float32)
rows, prev_end, bad = [], -1e9, False
for t in tim:
    p = plan.get(t["id"], {})
    at = max(float(p.get("at", 0.0)), prev_end + a.gap - t["onset"])
    with wave.open(t["wav"]) as w:
        clip = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
    i0 = int(round(at * SR)); seg = clip[: max(0, len(track) - i0)]
    track[i0:i0 + len(seg)] += seg
    start, end = round(at + t["onset"], 3), round(at + t["offset"], 3)
    if end > a.dur: bad = True; print(f"提醒：{t['id']} 在 {end} 秒才说完，超过片长 {a.dur} 秒", file=sys.stderr)
    rows.append({"id": t["id"], "show": t.get("show", t["say"]), "at": round(at, 3), "start": start, "end": end})
    prev_end = end
speak = sum(max(0.0, t["offset"] - t["onset"]) for t in tim)
chars = sum(len(re.sub(r'[\s，。？！、,.?!：:；;“”"‘’（）()《》—…-]', '', t.get("say", ""))) for t in tim)
if a.dur > 0 and (speak / a.dur > MAX_SPEAK or chars / a.dur > MAX_CPS):
    bad = True
    print(f"提醒：旁白偏满，说话占全片 {speak / a.dur:.0%}、平均每秒 {chars / a.dur:.1f} 字（上限 {MAX_SPEAK:.0%}、{MAX_CPS} 字），学生跟不上；删句子或缩短句子（片长没定死的也可以加长片长）后重跑", file=sys.stderr)
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
(out / "timeline.json").write_text(json.dumps({"dur": a.dur, "lines": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
pcm = (np.clip(track, -1, 1) * 32767).astype("<i2")
with wave.open(str(out / "narration.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
for r in rows: print(f"{r['id']:5s} {r['start']:6.2f}–{r['end']:6.2f}  {r['show']}")
sys.exit(2 if bad else 0)
