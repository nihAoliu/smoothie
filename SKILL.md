---
name: smoothie
description: 用一个 HTML 文件做 8–30 秒的产品动效短片（带配音的功能演示最长约 60 秒）：每一帧都是时间 t 的纯函数，Python 在无头 Chromium 里逐帧 seek、子帧平均做真实运动模糊、ffmpeg 编码并混入声音；没有 Remotion/React，没有构建步骤。触发词：动效短片、产品短片、发布片、teaser、HTML 动画成片、一镜到底、UI 动效演示、界面重建演示、节奏/转场/运镜诊断、"像幻灯片"、"没节奏"、motion film, product teaser, launch video, HTML motion, one-take, UI reel, beat sheet, motion blur render, sound from event table. 不用于：Remotion/React 工程（用 video-shotcraft）；口播 + 录屏的讲解视频（用 explainer-video）；长素材剪辑。
---

# Smoothie

一部片子 = 一个 `comp.html`。页面暴露 `window.smoothie`（契约见 `references/contract.md`），
任何画面状态都只由 t 推出；渲染器逐帧 seek、截图、在线性光里平均子帧、编码、混音。

```
lib/kin.js        动效库（缓动、闭式弹簧、入场、承接、接触、镜头、种子随机、预模拟）
lib/stage.js      Kin.mount(...) 安装页面契约 + Kin.ui 量 DOM 盒子
templates/comp.html  起步模板（已实现契约）
scripts/          doctor · stills · render · analyze · events · mix · check（Python 3.9）
references/       principles.md · contract.md · motion-catalog.md · workflow-examples.md
examples/demo/    9 秒原创示例 "Lull"（含事件表、混音、检查结果）
```

先跑一次：`python3 scripts/doctor.py`，`node lib/kin.test.js`。

## 工作方法（按顺序，不跳步）

### 1. 先量参考，再动手
有参考片就先跑 `python3 scripts/analyze.py ref.mp4 -o ref/`，把数字写下来：硬切点、镜头长度变异系数、
近静止帧占比、能量时间线、动作是 snap（前冲后长落）还是 glide（对称滑行）、有没有快切 burst。
新片之后用 `check.py --ref ref/analysis.json` 对着这些数字评判。没有参考就用 check 的默认门槛。

### 2. 先给三个画面级概念，让用户选
三个概念的**核心想法必须不同**，例如：一个元素贯穿全片不断变形；一次穿越尺度的镜头；前/后分屏；
连锁反应；产品界面自己表演。每个写清：开场钩子画面、段与段之间靠什么连接、配色。
默认不要沿用上一部片子的外观。

### 3. 节拍表（beat sheet）
表头：`时间 · 节拍 · 什么在动 · 什么静止 · 什么带进下一拍`。
- **节奏**：镜头/节拍长度差异要大，最短与最长至少 ~4 倍；至少一段近静止。禁止节拍器式等长切。
- **承接**：每个段落边界必须有一个可见的东西活下来并变成下一段（方框长成下一场景、圆从主体张开、
  镜头钻进卡片、碎片聚成 logo）。什么都没留下的边界就是"换幻灯片"。
  硬切只用于刻意的快切连击或片尾卡。

### 4. 素材
两条路：用 Playwright 实时录真实页面；或照截图在 HTML 里重建 UI（文案放一张表、状态写成 t 的纯函数、
高亮框从 DOM 量，用 `Kin.ui.box / textBox`）。每个动作都要看得到"原因"：指针路径、光标打字、
或者概念主体自己移动过去。

### 5. 在一个 HTML 里合成
- 一切由 t 推出；弹簧用闭式解（`Kin.spring`）；需要积分的东西用 `Kin.presim` 以固定步长、固定种子
  预先算好再按 t 采样；渲染路径上不出现 `Math.random`、`Date.now`、累积状态。
- 镜头：关键帧（每个关键帧自带缓动）、跟随主体时有提前/滞后、撞击时轻微抖动、静止时微漂移。
- 元素要小、留白要多；不要把整页缩略图塞进画面指望动作能看清。
- 用 `?live=1&hud=1` 实时预览，`?t=3.2` 钉住一帧。

### 6. 渲染
1. 先出静帧表：`python3 scripts/stills.py comp.html -o out/stills.png`，自己看图，修掉问题。
2. 1080p30 草稿：`python3 scripts/render.py comp.html -o out/film.mp4 --audio out/mix.wav`
3. 用户认可后再出终版：`--preset final`（2160p60，更多子帧）。
运动模糊 = 快门期间多次 seek 的截图在线性光里平均；页面报告屏幕位移（`travel`），
移动越远子帧越多。中断后重跑会续渲；只换声音用 `--remux-audio new.wav`。
资源：一次渲染只开一个 Chromium（`--workers` 个页面共用它），以低优先级运行（`--nice`，默认 10）；
同一台机器上的多个渲染自动排队，一次只跑一个（`--no-lock` 跳过）。批量渲染不要并行启动多个 render.py。

### 7. 声音
- 先音乐（免版税，或用户提供的曲子），再音效；音效要少，要**录制的**而不是合成的。
- 位置来自页面自己的事件表：`python3 scripts/events.py comp.html -o out/cues.json`（time · kind · pan · velocity）。
- `python3 scripts/mix.py --cues out/cues.json --sounds sounds/ --music bed.wav [--voice vo.wav] -o out/mix.wav`
  每种声音放几条 take，混音器轮换并做微小音高/音量变化，避免机械重复；全部共用一个房间混响；
  音乐在撞击下短暂让位、在人声下深度让位；响度约 −16 LUFS，峰值低于 −3 dBFS。
- 在已有配音/母带上混音时，**绝不让限幅器自动加增益**（有 `--voice` 时主增益只降不升）。

### 8. 给人看之前先自检
`python3 scripts/check.py out/film.mp4 --comp comp.html [--ref ref/analysis.json]`
逐项 PASS/WARN/FAIL：节奏（节拍长度变异系数）、留白（静止帧占比）、快切 burst（参考有才查）、
音频（峰值/削波/静音占比/响度）、快速运动是否有模糊、被跟踪的盒子是否出画、关键文字最小字高与停留时间。
有 FAIL 不交付；WARN 要在汇报里说明。

## 硬规则
- 不做节拍器式等长剪切；不替换掉已经定下的节拍。
- 不放整页缩略图期待动作可读。
- 不用粒子/彩纸/剪贴画图标（胶片条、硬币、齿轮、闪电之类）。
- 关键词必须有可读的停留时刻（`meta.read` 声明，check 会量）。
- seek 必须确定：同一个 t 永远同一帧，与调用顺序无关。
- 默认不复用上一部片子的外观。

## 交付时汇报
概念与节拍表、静帧表路径、成片路径、渲染耗时、`check.py` 的逐项结果（原样报告，包括 FAIL/WARN）、
哪些声音是占位的。

更多：`references/principles.md`（原则）、`references/contract.md`（页面契约）、
`references/motion-catalog.md`（每个动作的用途/参数/返回值）、`references/workflow-examples.md`（完整流程示例）。
