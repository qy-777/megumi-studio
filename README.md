# MEGUMI Studio

桌面端内置八个世界，可在本机游玩、调参、复盘和加载 Mod。模拟与重放使用随仓锁定的 MEGUMI Engine 1.0.0 标准 wheel。无需引擎源码、GPU 或远程模型。

[MEGUMI 项目家族](https://github.com/topics/megumi-simulation) · [引擎](https://github.com/qy-777/megumi) · [Mod 开发指南](docs/MOD_DEV_GUIDE.md) · [文档目录](docs/README.md)

## Windows 安装

在仓库根目录用 PowerShell 执行。需要 Python 3.13、Node.js 22 和 Microsoft Edge WebView2 Runtime。先编译前端，安装时会将静态文件和内置世界打入 Studio 包。

~~~powershell
py -3.13 -m venv .venv
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -I bootstrap.py
& $py -m pip install --no-deps --require-hashes -r requirements-sdk.txt
npm --prefix megumi_studio/web ci
npm --prefix megumi_studio/web run build
& $py -m pip install ".[test,package]"
& $py -m pip check
& $py -I -m megumi_studio.desktop.app
~~~

桌面服务只监听本机回环地址，默认自动选空闲端口。存档和 Mod 默认保存在 ~/.megumi_studio，可通过 MEGUMI_HOME 指定独立目录。仅安装可信来源的 Python 扩展。打开不受信任的世界前，请设置 MEGUMI_SANDBOX_MODE=1。

## 验收与单文件打包

~~~powershell
& $py -I -m pytest -q
& $py -I smoke.py
& $py -I megumi_studio/bundling/build.py
~~~

构建器自动执行 EXE --check。独立 EXE、压缩包和 build_report.json 位于 .megumi_runs/studio/<运行 ID>/artifacts/。源码变更后重新构建前端并安装 Studio，避免测试旧包。CI 的 Windows 构建也提供可下载产物。
