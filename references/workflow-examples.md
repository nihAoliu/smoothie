# 流程示例

以下命令都在 skill 根目录执行，`S=scripts`。

## A. 从零做一部 10 秒产品短片（无参考）

```bash
mkdir -p ~/films/acme && cp -r lib templates/comp.html ~/films/acme/
# 把 comp.html 里的 ../lib/ 改成 lib/
python3 $S/doctor.py
```
1. 写三个概念（核心想法不同），每个：钩子画面 / 段间承接 / 配色。用户选一个。
2. 节拍表，例如：

| 时间 | 节拍 | 动 | 静 | 带进下一拍 |
|---|---|---|---|---|
| 0.0–0.5 | 钩子：一根线画出来 | 线 | 底色 | 线 |
| 0.5–1.1 | 线长成输入框 | 框 | — | 框 |
| 1.1–2.7 | 打字 | 光标、镜头轻跟 | 框 | 查询文字 |
| 2.7–3.4 | 回车，结果升起 | 卡片 | 框 | Tue 卡片 |
| 3.4–4.2 | **停**：选中 Tue | 选框一次 | 全部 | Tue 卡片 |
| 4.2–5.0 | 钻进卡片，卡片展开成周视图 | 镜头、卡片 | — | 周视图 |
| … | | | | |

3. 在 `draw(t)` 里逐拍实现；`?live=1&hud=1` 预览。
4. 静帧表 → 自己看 → 修：
   `python3 $S/stills.py comp.html -t 0.3 1 2 3 4 5 6 7 8 -o out/stills.png`
5. 声音：
   ```bash
   python3 $S/events.py comp.html -o out/cues.json
   python3 $S/mix.py --cues out/cues.json --sounds sounds/ --music music/bed.wav -o out/mix.wav
   ```
6. 草稿：`python3 $S/render.py comp.html -o out/acme.mp4 --audio out/mix.wav`
7. 检查：`python3 $S/check.py out/acme.mp4 --comp comp.html --json out/check.json`
8. 用户认可后终版：`python3 $S/render.py comp.html -o out/acme_4k.mp4 --preset final --audio out/mix.wav`

## B. 有参考片：先量再做

```bash
python3 $S/analyze.py ref.mp4 -o ref/
cat ref/energy.txt            # 能量时间线，CUT 标出硬切
open ref/beats.png ref/energy.png
```
把 `ref/analysis.json` 里的 `beat_cv`、`still_share`、`bursts`、`style` 抄进节拍表的表头。
做完后：`python3 $S/check.py out/film.mp4 --comp comp.html --ref ref/analysis.json`，
节奏和留白会以参考为准（容差：cv ±max(0.15, 35%)，静止占比 ±12 个百分点）。

## C. 在已有配音上混音

```bash
python3 $S/mix.py --cues out/cues.json --sounds sounds/ --music bed.wav --voice vo.wav -o out/mix.wav
```
有 `--voice` 时主增益只降不升，限幅器不加补偿增益；音乐在人声下自动让位 10 dB（`--duck-voice`）。
如果结果比 −16 LUFS 小，脚本会说明原因而不是把配音推响。

## D. 只换声音 / 续渲 / 局部试渲

```bash
python3 $S/render.py comp.html -o out/film.mp4 --remux-audio out/mix_v2.wav   # 视频流原样复制
python3 $S/render.py comp.html -o out/film.mp4 --audio out/mix.wav            # 中断后重跑：已渲的帧会保留
python3 $S/render.py comp.html -o /tmp/try.mp4 --frames 120 160 --samples-max 8 --keep-frames
```
帧缓存在输出旁的隐藏目录 `.<名字>.frames/`，设置或 comp 改动后自动重来；`--fresh` 强制重来。

## E. 示例 Lull（examples/demo）

概念"一根线找到安静"：线 → 搜索框 → 打字"quiet hours this week" → 回车，三条结果升起 → 停在 Tue →
镜头钻进 Tue 卡片，卡片展开成周视图 → 安静时段逐天亮起，"11 quiet hours" → 安静块飞向中心、
周视图折叠成 logo 圆点 → 圆环封口 → "Lull" 字母落下 → "Find your quiet." 停到结尾。

```bash
cd examples/demo
python3 make_test_takes.py      # 仅测试用：程序生成的占位音效和音乐，正式片请换成录音
python3 ../../scripts/events.py comp.html -o out/cues.json
python3 ../../scripts/mix.py --cues out/cues.json --sounds sounds --music sounds/music/bed.wav -o out/mix.wav
python3 ../../scripts/render.py comp.html -o out/demo.mp4 --audio out/mix.wav --samples-max 8
python3 ../../scripts/check.py out/demo.mp4 --comp comp.html --json out/check.json
```
