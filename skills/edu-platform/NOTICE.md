# 出处

`prompts/平台扩写.md` 里的时长节奏表、各平台标题规则和教育内容禁忌，改编自 ZOORO-NEW/qianjin-content-repurposer（MIT，`references/platform-specs.md`、`transformation-rules.md`）：原规则面向一般自媒体，这里改成比赛要求的 30 秒–3 分钟竖屏教育视频，去掉制造焦虑、夸大、标题党的写法。写法参照 SenseNova Code2Video 的 enhance prompt（填模板 → 作答 → 存 JSON）。

11-30 第二版补充的「目的表」「搜索关键词」等，参考 2026-11 网上公开的创作经验文章，按教育视频改写。「平台界面遮挡」的数字是 11-30 用手机截了抖音、B站、小红书播放页量出来的（记录在 `测试/平台遮挡/`）。

`scripts/拆分.py` 为本项目所写：把 response.json 拆成各平台目录（需求、发布信息、素材），不让模型手抄文件。
