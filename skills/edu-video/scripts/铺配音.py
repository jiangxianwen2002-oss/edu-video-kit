"""把逐句配音按计划时刻铺到一条和片长等长的旁白轨上，同时写出全片唯一的时间表。

用法：python 铺配音.py lesson.json build/tts/timing.json --dur 40 --out build

lesson.json 里每句给 id 和计划开始时刻 at（秒，可省略）：
  {"lines": [{"id": "l1", "at": 0.3, "say": "...", "show": "..."}, ...]}
规则：每句从 max(计划 at, 上一句说完 + 0.25 秒) 开始，句子之间不会重叠；
时刻按 tts.py 实测的发声起止算（at + onset 才是真正开口的时刻）。

输出：
  build/timeline.json  每句 {id, show, at, start, end}：start/end 是真正开口和说完的秒数，画面和字幕都按它走
  build/narration.wav  48 kHz 单声道，长度正好等于 --dur
--dur 是目标片长；--max 是最多能放宽到的片长（不写就等于 --dur，片长定死）。给了 --max 的，内容讲完了还没到目标就把片子做短（最后一句说完留 1 秒）。
内容需要时（最后一句说完要留 1 秒收尾；旁白偏满：说话超过全片 75%，或平均每秒超过 3.3 字，英文一个词按 1.5 字算），
片长自动放宽，最多到 --max，并打印一句提醒；多出来的时间补到句子之间（先补停得最短的，每处最多补到停 2 秒），不堆在片尾；放宽到 --max 还放不下，就以非 0 退出，并说还要删多少字：学生跟不上，请删句子或缩短句子。
"""
import argparse, json, math, re, sys, wave
from pathlib import Path
import numpy as np

SR = 48000
MAX_GAP = 2.0   # 补停顿时每处最多补到停这么久；计划里本来就停得更久的不动
MAX_SPEAK, MAX_CPS = 0.75, 3.3   # 和交付说明标红的线一致
ap = argparse.ArgumentParser()
ap.add_argument("lesson"); ap.add_argument("timing"); ap.add_argument("--dur", type=float, required=True); ap.add_argument("--max", type=float)
ap.add_argument("--out", default="build"); ap.add_argument("--gap", type=float, default=0.25)
a = ap.parse_args()

plan = {l["id"]: l for l in json.loads(Path(a.lesson).read_text(encoding="utf-8"))["lines"]}
tim = json.loads(Path(a.timing).read_text(encoding="utf-8"))["lines"]
rows, prev_end, clips = [], -1e9, []
for t in tim:
    p = plan.get(t["id"], {})
    at = max(float(p.get("at", 0.0)), prev_end + a.gap - t["onset"])
    with wave.open(t["wav"]) as w:
        clips.append((at, np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768))
    start, end = round(at + t["onset"], 3), round(at + t["offset"], 3)
    rows.append({"id": t["id"], "show": t.get("show", t["say"]), "at": round(at, 3), "start": start, "end": end})
    prev_end = end


def 字数(say):
    """汉字一个算 1 字，英文单词或数字一个算 1.5 字（大约它的音节数）"""
    return len(re.findall(r"[\u3400-\u9fff]", say)) + 1.5 * len(re.findall(r"[A-Za-z0-9]+", say))


TAIL = 1.0
speak = sum(max(0.0, t["offset"] - t["onset"]) for t in tim)
chars = sum(字数(t.get("say", "")) for t in tim)
last = rows[-1]["end"] if rows else 0.0
cap = max(a.max or a.dur, a.dur)
soft = a.max is not None   # 片长没定死：跟着内容走，短了缩、长了放宽（最多到 --max）
need = max(last + TAIL if soft or last > a.dur else a.dur, speak / MAX_SPEAK, chars / MAX_CPS)
bad = need > cap + 1e-6
dur = min(cap, math.ceil(need * 2) / 2) if soft or need > a.dur else a.dur
if bad:
    over = max(last + TAIL - cap, speak - MAX_SPEAK * cap, (chars - MAX_CPS * cap) / MAX_CPS)
    print(f"提醒：放不下。{'最后一句 ' + str(round(last, 1)) + ' 秒才说完、' if last > cap else ''}说话 {speak:.0f} 秒、约 {chars:.0f} 字，"
          f"{cap:g} 秒的片最多放约 {MAX_CPS * cap:.0f} 字、说 {MAX_SPEAK * cap:.0f} 秒；还要删约 {min(math.ceil((over + 1) * chars / max(speak, 1)), math.ceil(chars)):.0f} 字（超了约 {over:.1f} 秒，多删 1 秒的量更稳）。"
          f"删句子或缩短句子后重跑，停顿留着（学生要跟得上，不要加快语速、不要压停顿）", file=sys.stderr)
elif dur < a.dur:
    print(f"片长按内容定为 {dur:g} 秒（目标约 {a.dur:g} 秒）：内容讲完了就收尾，不用为凑时长加内容", file=sys.stderr)
elif dur > a.dur:
    print(f"片长按内容定为 {dur:g} 秒（目标约 {a.dur:g} 秒，最多 {cap:g} 秒）。这是正常的，不用为凑 {a.dur:g} 秒删内容", file=sys.stderr)


def 补停顿(gaps, extra):
    """把 extra 秒补到句间停顿上：从最短的开始一起抬高，抬到用完或都到 MAX_GAP。返回每处补多少秒。"""
    room = lambda level: sum(max(0.0, level - g) for g in gaps)
    lo, hi = 0.0, MAX_GAP
    if room(hi) > extra:
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if room(mid) <= extra else (lo, mid)
        hi = lo
    return [max(0.0, hi - g) for g in gaps]


extra = dur - last - TAIL
if not bad and extra > 0 and len(rows) > 1:
    shift = 0.0
    for i, add in enumerate(补停顿([b["start"] - a_["end"] for a_, b in zip(rows, rows[1:])], extra), 1):
        shift += add
        for k in ("at", "start", "end"): rows[i][k] = round(rows[i][k] + shift, 3)
        clips[i] = (clips[i][0] + shift, clips[i][1])
    if shift >= 0.5: print(f"句子之间一共多停了 {shift:.1f} 秒，让学生跟得上（画面按 timeline.json 的新时间走）", file=sys.stderr)
track = np.zeros(int(round(dur * SR)), np.float32)
for at, clip in clips:
    i0 = int(round(at * SR)); seg = clip[: max(0, len(track) - i0)]
    track[i0:i0 + len(seg)] += seg
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
(out / "timeline.json").write_text(json.dumps({"dur": dur, "lines": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
pcm = (np.clip(track, -1, 1) * 32767).astype("<i2")
with wave.open(str(out / "narration.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
for r in rows: print(f"{r['id']:5s} {r['start']:6.2f}–{r['end']:6.2f}  {r['show']}")
sys.exit(2 if bad else 0)
