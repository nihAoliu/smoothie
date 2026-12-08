# 动作目录（lib/kin.js）

所有函数都是纯函数。约定：`t` 当前时间（秒），`a` 动作开始时间，`dur` 时长，`o` 可选参数对象。
矩形一律 `{x, y, w, h}`（可带 `r` 圆角）。

## 工具
| 函数 | 返回 | 用途 |
|---|---|---|
| `clamp(v, lo, hi)` · `lerp(a, b, k)` | number | 基础 |
| `span(t, a, b)` | 0..1 | t 在 [a,b] 中的进度（截断） |
| `remap(v, a0, a1, b0, b1)` · `smoothstep(a, b, v)` | number | 区间映射 |
| `window01(t, a, b, fade)` | 0..1 | [a,b] 内为 1、两端淡入淡出，用来控制显隐 |
| `lerpPt` · `lerpRect` · `round` | | |

## 缓动 `Kin.ease.*`、`easeFn(name|fn)`、`tween(t, a, dur, ease)`
`linear, quadOut, cubicOut, cubicIn, cubicInOut, quartOut, expoOut, expoIn, expoInOut, sineInOut, backOut`。
- `expoOut`：snap，结果出现、点击生效。
- `cubicInOut` / `sineInOut`：对称滑行，镜头与位移。
- `expoInOut`：形变承接（boxMorph 默认）。
`tween` 返回 0..1 的缓动后进度。

## 弹簧
| 函数 | 参数 | 返回 |
|---|---|---|
| `spring(t, {freq=2, damp=0.5, v0=0})` | freq：无阻尼频率 Hz；damp：阻尼比 ζ（<1 有回弹，=1 临界，>1 过阻尼） | 从 0 到 1 的闭式解，t≤0 时为 0 |
| `springAt(t, a, from, to, o)` | | 从 a 时刻开始、from→to |
| `settleTime(o, tol=0.005)` | | 进入并保持在 ±tol 内所需秒数，用来排节拍 |

## 入场
| 函数 | 返回 | 说明 |
|---|---|---|
| `riseWord(t, a, i, {stagger=.06, dur=.5, dist=28, blur=6, ease})` | `{y, opacity, blur, k}` | 第 i 个词上浮出现 |
| `dropLetter(t, a, i, {stagger=.05, fall=.32, height=90, squash=.22})` | `{y, sx, sy, opacity}` | 字母下落，落地压扁回弹；`transform-origin` 设在底部 |
| `bounceIn(t, a, {freq=3.2, damp=.45})` | `{scale, opacity}` | 弹簧过冲出现 |
| `exitUp(t, a, {dur=.4, dist=40})` | `{y, opacity, scale}` | 上浮离场 |
| `maskReveal(t, a, {dur=.6, dir='left', slide=24})` | `{reveal, offset, clipPath}` | 遮罩揭示，`clipPath` 可直接写进 CSS |
| `typewriter(t, a, text, {cps=14, blink=1.1})` | `{text, count, caretOn, done}` | 打字 + 光标（打字时常亮，停下后闪烁） |
| `typewriterTimes(a, text, {cps})` | `[t…]` | 每个非空格字符出现的时刻，直接做打字音效事件 |

## 承接
| 函数 | 返回 | 说明 |
|---|---|---|
| `boxMorph(t, a, dur, from, to, {ease})` | `{x,y,w,h,r,k}` | 矩形（含圆角）变成另一个矩形：线→输入框、卡片→全屏、全屏→logo |
| `circleReveal(t, a, dur, cx, cy, w, h, {r0, ease})` | `{cx,cy,r,clipPath}` | 圆从一点张开直到盖住整个画面 |
| `zoomInto(t, a, dur, target, view, {fill=.9, zoom0=1, center0})` | `{x, y, zoom, k}` | 相机值：把 target 推到占满 fill 的画面；缩放在对数空间插值 |
| `arcHop(t, a, dur, p0, p1, {height=120})` | `{x, y, angle, k}` | 抛物线跳跃，angle 为沿路径方向（度） |
| `converge(t, a, dur, points, target, {stagger=.03, endScale=.2, keep, ease})` | `[{x,y,scale,opacity,k}]` | 碎片聚向一点 |
| `ringSeal(t, a, dur, {r=60, width=6})` | `{sweep, r, width, dash, circumference}` | 圆环画一圈封口，闭合瞬间微微鼓起；`dash` 用于 SVG `stroke-dasharray` |

## 接触
| 函数 | 返回 | 说明 |
|---|---|---|
| `impact(t, at, {amp=.12, dur=.6, r0=0, reach=80, opacity=.6})` | `{sx, sy, ringR, ringOpacity}` | 撞击：主体压扁回弹 + 扩散环 |
| `press(t, at, {down=.07, depth=.05})` | `{scale, depth}` | 按钮按下再弹回 |

## 镜头
| 函数 | 返回 | 说明 |
|---|---|---|
| `camAt(keys, t)` | `{x, y, zoom, rot}` | 关键帧 `[{t, x, y, zoom, rot, ease}]`；`ease` 作用于到达该关键帧的那一段；(x,y) 是画面中心看着的世界坐标 |
| `parallax(cam, depth, view)` | 同上 | depth 1 = 相机平面，0 = 无穷远 |
| `shake(t, at, {amp=6, dur=.5, freq=18, seed})` | `{x, y, rot}` | 撞击后衰减抖动（种子噪声，确定） |
| `slowPush(t, {amp=4, period=7, seed, rot})` | `{x, y, rot}` | 慢漂移 |
| `camAdd(cam, off1, off2, …)` | cam | 叠加偏移 |
| `camCSS(cam, view)` | string | 给世界层用的 CSS transform（`transform-origin: 0 0`） |
| `camProject(cam, rect, view)` | rect | 世界矩形 → 屏幕矩形（交给 boxes() 或屏幕层接手） |
| `follow(pathFn, t, lag)` · `lead(pathFn, t, ahead)` | | 滞后跟随 / 提前看 |

## 随机与预模拟
| 函数 | 说明 |
|---|---|
| `rng(seed)` → `{next, range, int, pick}` | 确定的伪随机流；在加载时生成表，不要在 draw 里按调用次数取值 |
| `noise1(seed, x)` | 平滑一维噪声，−1..1 |
| `hash32(n)` | 整数哈希 |
| `presim(init, stepFn, duration, rate=240)` → `sample(t)` | 固定步长预先积分（状态可为数或数组），按 t 线性插值采样 |

## 页面辅助（lib/stage.js）
| 函数 | 说明 |
|---|---|
| `Kin.mount(spec)` | 安装契约，见 contract.md |
| `Kin.ui.box(el)` | 元素在舞台像素中的盒子（自动除掉预览缩放） |
| `Kin.ui.textBox(el, from, to)` | 文本第 from..to 个字符的盒子，用于高亮框 |
| `Kin.ui.fontPx(el)` | 实际上屏字号（含所有祖先缩放） |
| `Kin.ui.pad(rect, p)` · `Kin.ui.center(rect)` | |
