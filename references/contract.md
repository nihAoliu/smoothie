# 页面契约（window.smoothie）

渲染器、静帧、事件导出和检查器只通过这个对象和页面打交道。最省事的方式是调用
`Kin.mount(spec)`（`lib/stage.js`），它会帮你装好整个对象和预览参数。

## 页面结构

```html
<div id="stage"> … 所有画面 … </div>
<script src="lib/kin.js"></script>
<script src="lib/stage.js"></script>
<script>
  Kin.mount({
    duration: 9.2, fps: 30, width: 1920, height: 1080,
    draw: function (t) { /* 只根据 t 设置样式 */ },
    keep:  [{ id: 'hero', from: 5.0, to: 7.0, tolerance: 2 }],     // 这些盒子在时间段内必须完全在画内
    read:  [{ id: 'title', from: 2.6, to: 4.1, selector: '#title' }], // 关键文字的阅读窗口
    boxes: function (t) { return { hero: {x, y, w, h} }; },         // 舞台像素坐标（相机投影之后）
    travel: function (t0, t1) { return px; },                       // 可选；缺省由 boxes 推算
    cues: function () { return [{ t: 2.75, kind: 'press', pan: 0, vel: 1 }]; },
    ready: somePromise                                              // 可选：额外资源加载完成
  });
</script>
```

## window.smoothie 成员

| 成员 | 类型 | 说明 |
|---|---|---|
| `version` | number | 契约版本（1） |
| `meta` | object | `{duration, fps, width, height, keep[], read[], hasBoxes, hasTravel, hasCues}` |
| `ready` | Promise | 字体、`<img>` 解码、`spec.ready` 都完成后 resolve，并已画好 t=0 |
| `seek(t)` | → Promise | 画出 t 时刻，等待所有图片解码后 resolve。必须幂等、与调用顺序无关 |
| `boxes(t)` | → `[{id,x,y,w,h}]` | 被跟踪元素在**舞台像素**里的盒子（已过相机）。用于取景检查和默认 travel |
| `travel(t0,t1)` | → number | t0→t1 之间最快元素在舞台像素里走过的路程。渲染器据此决定子帧数 |
| `cues()` | → `[{t,kind,pan,vel,…}]` | 声音事件表，按 t 排序。`pan` −1..1，`vel` 0..1；可带 `gain`(dB)、`pitch`(半音)、`take` |
| `textSizes(t)` | → `[{id,px,words,found}]` | 当前时刻处在阅读窗口内的文字，其实际上屏字号（经过所有缩放）和词数 |

坐标约定：舞台固定为 `width × height` 像素；渲染时视口等于舞台尺寸，`device_scale_factor = 输出高 / height`，
所以 4K 输出不改页面布局，只是更清晰。

## 查询参数

| 参数 | 作用 |
|---|---|
| `?live=1` | 实时循环播放，舞台缩放适应窗口 |
| `?t=3.2` | 钉住某一帧（同样缩放适应窗口） |
| `?from=2&to=5` | live 模式下只循环这一段 |
| `?rate=0.25` | live 模式慢放 |
| `?hud=1` | 左下角显示时间（渲染时不加参数，所以永远不会出现在成片里） |

## 确定性要求

- `draw(t)` 只读 t 和常量表；不得依赖上一次调用的结果（不要缓存"上一帧位置"）。
- 随机用 `Kin.rng(seed)` / `Kin.noise1(seed, x)`；需要积分的用 `Kin.presim(...)` 在加载时算完。
- 可以在 `draw` 里量 DOM（`offsetWidth`、`Kin.ui.box`），因为布局本身由 t 决定；但不要把量到的值存进跨帧变量。
- CSS transition / animation 一律不用（它们跟着真实时钟走）。视频素材请先抽帧成图片序列再按 t 切换。
