本整合包免费提供。创意工坊素材及脚本归各自作者所有，原作者链接见 README.md。全部 73 项锁定版本模组与配套配置均由 GitHub Release 的 L4D2-Mods-Bundle.zip 统一封存分发，并在玩家电脑上结合本机官方游戏文件生成队伍面板、袖口与命中反馈资源。
SourceMod 插件源码（含 coop_frenzy.sp、coop_survivor_identity.sp、coop_autojoin.sp、coop_team_status.sp）在 sources 目录，采用 GPLv3；对应二进制已移除开发机的调试路径。编译使用 SourceMod 1.12.0.7246 的 spcomp 和随附 include，其中 coop_frenzy.sp、coop_survivor_identity.sp、coop_autojoin.sp 另需固定版 Left4DHooks 的 scripting/include/left4dhooks.inc 及其包含的头文件，来源见 host-sources.json。
coop_sights、coop_hit_hud、coop_team_hud 为 Source 1 游戏的本地适配组件，使用 Valve SDK；许可及第三方声明见本目录。8 人队伍面板控件、角色第一人称手臂与命中反馈 HUD 资源由 tools/native_resource.py 在安装时直接读取玩家本机 App 550 游戏资源生成，本仓库与封存包均不二次分发官方游戏素材。构建依赖版本见 tools/host-sources.json。
VPK 解析器的署名和 MIT 许可见 tools/vpk/LICENSE。安装器从原发布渠道下载内置 Python 运行环境与房主组件并校验固定 SHA-256。
