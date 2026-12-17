# 出处

- 导师形象用 [DiceBear](https://github.com/dicebear/dicebear)（代码 MIT 许可）的 **Micah** 画风：原作 Micah Lanier「Avatar Illustration System」（https://www.figma.com/community/file/829741575478342595），许可 **CC BY 4.0**（https://creativecommons.org/licenses/by/4.0/），DiceBear 做了改编。用到的成片要署名（`导师.py` 会打印署名一行）。12-01 前用的是 Avataaars（Pablo Stanley，免费商用），因为只有表情嘴、没有说话嘴而换掉。
- `assets/形象预设.json` 里的 6 个老师形象（Micah 的发型、眼镜、衣服组合）、`scripts/导师.py`（按逐字时间和拼音定嘴型、眨眼、点头、裁圆叠进画面）为本项目所写；拼音用 [pypinyin](https://github.com/mozillazg/python-pinyin)（MIT 许可），声母韵母到嘴型的对应参照动画常用的 Preston Blair 口型表。
- `scripts/真人.py`（老师本人照片版）调阿里云百炼的声动人像 `videoretalk` 接口（异步生成）：用照片做一段 5 秒底片，由接口按旁白循环、改口型；照片和声音只上传到百炼的临时存储（48 小时有效），用老师本人照片和声音必须先得到老师授权。
- `assets/face_detection_yunet_2023mar.onnx`：OpenCV 的 YuNet 人脸检测模型（[opencv_zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)，MIT 许可，原样使用），`scripts/真人.py` 用它在上传前查照片里是不是只有一张脸，并以脸为中心取正方形。
