# 引擎接口

Studio 使用 [MEGUMI SDK](https://github.com/qy-777/megumi)。应用负责选择可信世界和授权席位，SDK 负责编译、动作结算、私有投影及重放。桌面端维护存档与用户目录。

在已安装 Studio 的环境中，可独立核验内置世界。

~~~sh
python -I -m megumi_studio smoke council_1627
python -I -m megumi_studio.tools.worldcheck afterglow
~~~
