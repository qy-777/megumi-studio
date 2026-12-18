# Studio 架构

megumi_studio/registry.py 将内置 ID 解析为应用包内的模板路径，再交给已安装的 SDK。server/worlds.py 管理用户目录、外部导入与受限会话。桌面壳和前端只通过回环 HTTP 通信。

内置模板和前端构建结果随 Studio 安装。运行时不访问相邻仓库。升级时同时检查 bootstrap.py 的发行版本、requirements-sdk.txt 的摘要与 pyproject.toml 的版本。前端动作菜单从已校验的 wheel 生成。独立验收会比对安装的引擎字节和菜单契约。
