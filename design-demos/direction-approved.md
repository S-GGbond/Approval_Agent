# 方向选择记录

- 展示版本：方向 1 浅色仪器工作台、方向 2 深色调度控制台、方向 3 中文编辑决断台。
- 截图：`design-demos/dir-1.png`、`design-demos/dir-2.png`、`design-demos/dir-3.png`。
- 移动端截图：`design-demos/dir-1-final-mobile.png`、`design-demos/dir-2-final-mobile.png`、`design-demos/dir-3-final-mobile.png`。
- 用户选择原话：「1 · 浅色仪器工作台」。
- 选定方向：以 `design-demos/dir-1.html` 为视觉与交互基础，接入正式 Hook Bridge API。
- 实施约束：保留真实批准/拒绝、事件流、连接状态、空状态、新审批提示音；删除演示数据、模拟断网与重置功能；不改动后端接口语义。
## 迭代 1 · 2026-11-26 · 液态玻璃化（同一项目内已选定方向的迭代，豁免三方向门）

- 用户原话：「你可以添加液态玻璃组件，然后整体为浮动这种，大R角」。
- 变更：全部面板改为浮动玻璃拟态（半透明 + backdrop-filter blur + 22px 大圆角 + 悬浮阴影），按钮/筛选 chip/批量按钮改胶囊形；背景加入柔和彩色光斑衬托玻璃；移动端同步浮动化。
- 保留：三栏结构（队列左/详情中/上下文右）、红黄绿三灯、全部交互与 API 语义。
- 截图：`design-demos/glass-r1-desktop.png`、`design-demos/glass-r1-mobile.png`。
- 验证：design_lint 无红灯、JS 语法通过、三灯回归通过。