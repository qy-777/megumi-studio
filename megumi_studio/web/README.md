# MEGUMI Studio · 桌面版前端

前端只通过标准本地 HTTP API（`/api/*`）与 FastAPI 通信，不使用任何桌面壳私有 Bridge；
源码不硬编码角色名或剧情，全部展示文本来自 `scenario.yaml` / `ui.yaml` 与接口返回值。

[安装、运行与打包](../../README.md)

体验模式只展示角色可见的信息。终局可导出 PNG、逐轮复盘、读档改写并比较个人最佳响应和 CFR+ 参考策略。
调参模式只显示模板声明的滑块。锁定基线后可比较均值和下尾，展开工具栏可体检和求解。带入体验时沿用当前覆盖值。

## 本地 Mod

1. 打开 Mod 库，选择模板，填写新 ID 和标题并克隆。内置模板只读。
2. 在桌面版打开目录，用编辑器修改 `~/.megumi_studio/worlds/<id>/scenario.yaml` 的动作、资源和规则，或修改 `ui.yaml` 的标签与控件。设置 MEGUMI_HOME 可切换工作目录。
3. 热重载会重读配置并清除临时调参。错误模板单独列出。修正后再次刷新，运行世界体检，再试玩或导出 .megumi 包。

热重载解析配置文件，不执行 Mod 中的任意程序。新增引擎机制需要在源码中实现并重新打包。
浏览器版和无图形环境可复制路径。桌面检查请运行 `python -m megumi_studio.desktop.app --check`。

## 验收

在独立的 MEGUMI_HOME 下运行本地服务，然后在 web 目录运行 `npm run build` 和
`node check.mjs http://127.0.0.1:8000`。检查会导入、克隆测试 Mod。
