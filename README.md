# 视频题目自动切图工具

这个工具会按画面变化幅度自动把视频切成一组图片，适合把讲题视频、录屏里的每一道题导出成连续截图。

## 功能

- 按采样帧之间的差异自动识别题目切换
- 每个稳定片段导出一张代表图
- 支持只截取题目区域
- 自动生成 `manifest.csv` 记录每张图对应的视频时间点

## 安装

```bash
python3 -m pip install -r requirements.txt
```

## 基本用法

```bash
python3 extract_questions.py input.mp4 -o output_questions
```

导出后目录类似：

```text
output_questions/
├── manifest.csv
├── question_001_00-00-01-000.png
├── question_002_00-00-17-500.png
└── question_003_00-00-32-000.png
```

## 常用参数

```bash
python3 extract_questions.py input.mp4 \
  -o output_questions \
  --sample-fps 2 \
  --diff-threshold 6 \
  --stable-seconds 1.0 \
  --min-segment-seconds 2.0 \
  --roi 120,200,1400,900
```

- `--sample-fps`：每秒检测多少帧。题目切换不快时，`1` 到 `3` 一般够用。
- `--diff-threshold`：画面变化阈值。内部会综合像素差和感知哈希差，值越小越敏感。
- `--stable-seconds`：检测到新题后，等待多久再截图，避免切换动画或翻页残影。
- `--min-segment-seconds`：忽略太短的片段，避免误判。
- `--roi`：只对题目区域进行检测和导出，格式 `x,y,w,h`。

## 调参建议

- 题目页切换很明显：先用默认参数。
- 有轻微滚动、鼠标移动、水印闪动：把 `--diff-threshold` 调大到 `8` 到 `14`。
- 切得太碎：增大 `--min-segment-seconds`，或者增大 `--diff-threshold`。
- 漏切：把 `--diff-threshold` 调小，或者把 `--sample-fps` 调高到 `3` 到 `5`。
- 只想保留题目区域：配合 `--roi`，效果通常明显更稳。

## 适用场景

- 录屏里每一页是一道新题
- 老师翻页后题面稳定停留数秒
- 需要批量抽出题图做 OCR、整理、标注

如果你后面需要，我可以继续把它扩成：

- 带桌面窗口的拖拽版
- 自动去重更强的版本
- 自动识别题号并重命名
- 自动裁掉黑边、工具栏、水印
