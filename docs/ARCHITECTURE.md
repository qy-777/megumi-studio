# Studio 架构

megumi_studio/registry.py 将内置 ID 解析为应用包内的模板路径，再交给已安装的 SDK。server/worlds.py 管理用户目录、外部导入与受限会话。桌面壳和前端只通过回环 HTTP 通信。

内置模板和前端构建结果随 Studio 安装。运行时不访问相邻仓库。更新 SDK 时必须同步 vendor 中的 wheel、requirements-sdk.txt 的摘要、pyproject.toml 的版本和 web/action_menu.js。独立验收会比对安装的引擎字节和菜单契约。
