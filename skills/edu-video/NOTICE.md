# 第三方材料出处

以下文件原样取自 SenseNova Code2Video（https://github.com/OpenSenseNova/SenseNova-6.8-Code2Video ，提交 776ae79824e338ba5d63fef66167455edc94ad26），按 Apache-2.0 使用（见其 Hugging Face 模型卡）：

- `prompts/enhance_prompt.md`、`prompts/README.zh-CN.md`
- `scripts/capture.mjs`、`scripts/tts.py`（原 `skills/code-video/scripts/`）

修改：
- `scripts/capture.mjs` 启动浏览器的部分（原第 33–44 行）：优先用真显卡（macOS Metal、Windows D3D11、Linux 系统默认），启动失败或 WebGL 不可用时退回原来的 SwiftShader 软件渲染；其余未改。
- `scripts/tts.py` 加了老师本人声线：`voice` 写老师档案目录（档案.json 里有复刻音色）时，改用阿里云百炼 CosyVoice 合成（新增 `teacher()`、`synth_cosyvoice()` 两个函数，合成处多一个分支，文件说明加两行）；其余未改。
- `prompts/enhance_prompt.md` 删去 2.5 节第 12 项「Check and revise」（原第 13 项「Delivery」顺延为第 12 项），制作阶段的检查以 `SKILL.md` 的清单为准；其余未改。

`assets/fonts/NotoSansSC.ttf`：思源黑体 / Noto Sans SC 可变字体，SIL Open Font License 1.1，许可全文见同目录 `NotoSansSC-OFL.txt`。

`SKILL.md` 第 1 步末尾「避开默认样子」一段，改编自 HyperFrames（https://github.com/heygen-com/hyperframes ，Apache-2.0）`skills/hyperframes/references/spec.md` 的「BANNED by default」清单：选了其中三条译成中文（深色空底上漂小图、角落标签和边框装饰、全部同一种淡入），加了「深色本身可以」「照老师的」两处说明；「整条片画面始终不变」一条及其「一图逐步变化可以」的说明为本项目所加。

流程编排参考同学提供的《教学视频第一轮制作手册》。`SKILL.md`、`scripts/铺配音.py`、`scripts/预览.mjs`、`scripts/渲染.mjs` 为本项目所写。
