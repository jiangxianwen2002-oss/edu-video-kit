---
name: edu-video
description: 教学短视频 edu-make 里的一步（做画面和配音），通常由 edu-make 调用：老师要做、要改一条教学视频时用 edu-make，不要直接用本 skill。把老师的需求（一句话、教案或课本段落，加上平台和时长）做成一条有配音的教学动画 MP4：先扩写成详细制作说明，再出分镜，然后按固定清单写网页动画、逐句配音、按实际语音排时间、截图预览、逐帧渲染、合成。只有单独要这一步（拿到写好的 TEACHER_INPUT.md，只做画面、配音和渲染）、不做整条视频时，才直接用这个 skill。
---

# 教学动画视频

一条视频分四步做完：**扩写 → 分镜 → 制作 → 交付**。

任务目录（当前目录）里应有 `TEACHER_INPUT.md`：老师的原话，以及平台、尺寸、时长、配音、下游合成要求等事实。照它做；它没写的，按本文件的默认值。

下文 `<skill>` 指本 skill 目录。下文的 `python <脚本>` 用 `uv run --project <仓库> python <脚本>` 运行（`<仓库>` 是本 skill 往上两级、有 `pyproject.toml` 的文件夹，uv 会自动装好要用的包，各系统一样）。配音只用本 skill 的 `tts.py`，画面只用 `渲染.mjs`；不准用系统自带的配音（如 `say`），不准自己写渲染或做幻灯片代替。脚本跑不通就照报错修，修不好就停下说卡在哪。Node 脚本需要 playwright 和 ffmpeg。

**从 edu-make 进来时**（任务目录在 `出片/…/制作过程/3_<平台>/`）：配音、预览、渲染、合成、封面都由 `edu` 的命令跑（`edu 下一步` 会告诉你跑哪条），你只照下面写内容（request.md、response.json、dense_prompt.md、BRIEF.md、SPEC.md、lesson.json、index.html、scene.js、out/版面.json、cover.html），最后那句「成片教学内容暂未审核」不用说。

## 1. 扩写

读 `<skill>/prompts/enhance_prompt.md` 和 `<skill>/prompts/README.zh-CN.md`。把 `{{USER_INSTRUCTION}}` 换成 `TEACHER_INPUT.md` 的全文，`{{ASSETS_JSON}}` 按任务目录 `assets/` 里真实存在的素材填写（`note` 写老师对它的说法，如「风格参考」；`meta` 用 ffprobe 实测；没有素材就填 `[]`），代入后的完整消息存为 `request.md`。

然后由你自己按模板作答，结果存为 `response.json`（保留 `is_video_request` 和 `dense_prompt`），把 `dense_prompt` 正文存为 `dense_prompt.md`。写清哪些事实来自老师材料、哪些属于原创演示。

定画风和镜头时，避开模型最容易落进的默认样子：深色或纯色空底上一张小图漂在中间（深色本身可以，问题是空和图小）；整条片画面始终不变、只在原地加几个标注（同一张图跟着讲解逐步长出新东西、推导解题一图到底，是可以的）；角落小标签、边框、角标这类装饰；所有东西都用同一种淡入出现。老师在 `TEACHER_INPUT.md` 里写了风格、给了参考素材或指定了画面的，照老师的。

## 2. 分镜

根据 `TEACHER_INPUT.md` 和 `dense_prompt.md` 写 `BRIEF.md` 和 `SPEC.md`。`dense_prompt.md` 要求先研究素材的（抽帧、取色、看字体和版式等），在写 `SPEC.md` 前做完，结论写进 `SPEC.md`。

- 镜头数量、教学顺序、每镜预计起止时间由你定，合计约等于要求的总时长；内容讲完了还没到时长，就把片子做短，不靠拉长停顿或空镜撑时长；老师明确写出的顺序、时间点、停顿要保留。安排了提问的，写明何时问、留白多久、何时揭晓。
- `BRIEF.md` 用中文表格逐镜列出：镜头编号、预计起止时间、教学目的、可见画面与动作、旁白原文。
- `SPEC.md` 写总时长、尺寸、帧率、语言、音色、输出格式。默认（需求没写时）：竖屏 1080×1920、30 fps、普通话、H.264 + AAC；音色用 `模型配置.json` 里的「默认配音音色」（环境变量 `EDU_MODEL_CONFIG` 指的那份；没设就从任务目录往上找，再从 `<skill>` 往上找；都找不到就用 `zh-CN-XiaoxiaoNeural`）。需求里说成片会在下游叠字幕或数字人的，在 `SPEC.md` 里定下给它们空出的位置和样式（字幕的字体、字号、颜色，数字人圆的底色和外圈颜色），跟画面风格搭、在画面上看得清，老师有要求按老师的；字幕的底框和画面同一色调：浅色画面用浅色半透明底框配深色字，或不要底框只加描边，深色画面用深色底框或描边配浅色字，不要在浅色画面上压深色块，也不要在深色画面上压白块；设计画面时避开这些位置。

## 3. 制作

1. **台词**：写 `lesson.json`：`{"voice": ..., "rate": "+0%", "lines": [{"id": "l1", "at": 计划开始秒, "say": 朗读文本, "show": 屏上文字}]}`。排 `at` 时给学生跟上的时间：关键结论或画面变化之后，下一句大约晚 1–1.5 秒再开始，让画面停住，一般不超过 2 秒（老师要求留思考时间的照老师的）；整条旁白大约每秒 3 个字，放不下就删句子，不要挤。这些是大概的尺度，不用为凑数加空镜。需求说用老师本人声音的（给了老师档案目录，如 `老师档案/王老师`），`voice` 就写这个目录，配音会用档案里复刻好的老师音色（老师给了档案就是要用本人声音，配音调用的服务是本 Skill 配好的，直接用，不用再问老师）；档案里还没有「声音」的，先跑 `python <skill>/scripts/复刻声音.py <档案目录>`（只做一次）。
2. **配音**：`python <skill>/scripts/tts.py lesson.json build/tts`，再 `python <skill>/scripts/铺配音.py lesson.json build/tts/timing.json --dur <总时长> --out build`（时长是「约多少」、没定死的，加 `--max <最多秒数>`，内容需要时片长自动放宽到这个数以内）。得到时间表 `build/timeline.json` 和旁白 `build/narration.wav`（片长以 timeline.json 的 dur 为准）；报放不下（学生跟不上）就照提示删掉那么多字再重跑（`tts.py` 只重配改过的句子），同时把 `BRIEF.md` 里对应的旁白一起改掉。配音只用 `tts.py`（edge-tts 要联网；用老师档案的走老师本人的声音），不要换成别的配音方式（系统自带的 `say` 等）；连不上就停下，把报错原样报告。
3. **动画**：写 `index.html`、`scene.js` 和需要的样式，用 SVG 或 Canvas，按内容选，按 `build/timeline.json` 的时间走。只用任务目录里的本地资源，不从网上加载；字体从 `<skill>/assets/fonts/` 里按画面风格挑（读同目录的 `字体.md`：中文有思源黑体、思源宋体、霞鹜文楷、得意黑、站酷快乐体，英文有 Inter、Source Serif 4、JetBrains Mono、Caveat），用 `@font-face` 写成 `url(fonts/<文件名>)` 引用，不用复制（预览和渲染会从 `<skill>/assets/fonts/` 提供；要用别的字体才放进任务目录的 `fonts/`）；思源黑体 `NotoSansSC.ttf` 总放在字体栈最后当后备。提供 `window.seek(t)`（t 是秒）；`window.DUR` 等于总时长；字体、数据和首帧就绪后设 `window.READY = true`。从其他时刻跳回同一时刻时，应能重现相同的画面。
4. **预览**：`node <skill>/scripts/预览.mjs . --size <宽x高> --at <2–4 个能体现核心概念的秒数>`，看截图，修好看到的明显问题（重叠、空白、画错、物理不对、内容压到给字幕或数字人空出的位置），然后进入渲染。
   `TEACHER_INPUT.md` 写了「决策模式」的，修好以后再截一组给老师看的图：`node <skill>/scripts/预览.mjs . --size <宽x高> --at <4–6 个秒数> --outdir preview/给老师`。秒数从头到尾铺开，每张落在一句关键旁白正在说的时候，第一张取开头，最后一张取结尾。画面上有你拿不准、老师一看就能定的，可以写 `preview/给老师/待定.json`（`[{"问题": "...", "选项": [{"名": "...", "说明": "..."}]}]`，最多一个问题，第一个选项是你推荐的）；没有就不写。需求里说下游要叠字幕或数字人的，先照第 4 步写好 `out/版面.json`（给老师看的图会按它画出字幕和数字人的位置）。截完就停下，回复一句「画面预览好了，等老师看」，不要渲染。收到「老师放行」再接着渲染；收到「老师的选择：……」就照着改（改了台词的，照第 2 小步重配，同步改 `BRIEF.md`），改完重新截这组图，再停下等老师。
5. **渲染**：`node <skill>/scripts/渲染.mjs . --size <宽x高> --fps <帧率> --dur <总时长> --out out/picture.mp4`，等它返回再合成。
6. **合成**：`ffmpeg -y -i out/picture.mp4 -i build/narration.wav -map 0:v -map 1:a -vf scale=in_range=full:out_range=limited -color_range tv -c:v libx264 -pix_fmt yuv420p -c:a aac -ar 48000 -ac 2 -shortest out/final.mp4`。

7. **封面**（需求里有「封面」的）：写 `cover.html`，用和视频一样的字体、配色和版式，把大字和副标题排成一张封面，可以用视频里最能代表主题的画面元素；页面里设 `window.READY = true`、给一个什么都不做的 `window.seek`。然后 `node <skill>/scripts/预览.mjs . --page cover.html --size <封面宽x高> --at 0 --outdir out/封面`，把截出的图改名为 `out/封面.png`，看一眼字清楚、没出界。

遇到代码或渲染报错，修好后继续；配音连不上按上面说的停下报告。

## 4. 交付

- 成片 `out/final.mp4`；需求里有封面的，还有 `out/封面.png`。
- 需求里说下游要叠字幕或数字人的：`out/版面.json`，写明给它们空出的位置和定好的样式（不要数字人就不写 `数字人`）：
  ```json
  {"字幕": {"顶部y": 字幕带上沿的 y, "左": 字幕区左边 x, "右": 字幕区右边 x, "对齐": "居中 / 左 / 右", "最多行数": 2,
            "字体": "fonts/字体文件", "字号": 数字, "字色": "#RRGGBB", "描边": "#RRGGBB 或 null", "底色": "#RRGGBBAA 或 null"},
   "数字人": {"圆心": [x, y], "半径": 数字, "底色": "#RRGGBB", "圈色": "#RRGGBB"}}
  ```
  只能写这些项（字幕、数字人两个 Skill 认的就是这份清单），不需要的项可以不写，用它们的默认值。字幕区要避开数字人圆：把字幕的「左」「右」收窄到圆的一侧，或者把圆放到字幕带外面。字幕字体要选字全的（思源黑体、思源宋体、霞鹜文楷），缺的字会用 `fonts/NotoSansSC.ttf` 补。
- `RUN.md`：按顺序写下实际运行的命令、执行目录、解释器、输入输出文件，供手动复做。
- 单独用本 skill 时，最后一句话汇报：成片位置、规格、交付状态「制作完成，成片教学内容暂未审核」。从 edu-make 进来的不说这句，交回 edu-make。
