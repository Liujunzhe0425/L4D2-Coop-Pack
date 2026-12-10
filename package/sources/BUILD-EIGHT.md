# 构建八人房组件

在 Windows 的 **x86 Native Tools Command Prompt for Visual Studio** 中运行。安装 Python 3、MSVC 的 x86 C++ 工具及 Windows SDK。另准备以下上游源码或工具。

- SourceMod 1.12.0.7246 的 Windows 版提供 spcomp.exe 与标准 include。[SourceMod 发布页](https://github.com/alliedmodders/sourcemod/releases/tag/1.12.0.7246)
- 使用本发行版固定的 Left4DHooks 的 sourcemod/scripting/include 目录，其中包含 left4dhooks.inc。[Left4DHooks 源码](https://github.com/SilvDev/Left4DHooks/tree/f90ae5e62228e0b7baf12cda922e3fd40db844f4/sourcemod/scripting/include)
- 使用 AlliedModders 的 L4D2 SDK，包括 public 目录与 lib/public 中的 32 位 tier1、tier0、vstdlib 导入库。构建脚本单独取得一个兼容的 IPanel 接口声明，并核对其 SHA-256。离线构建可传入同一文件的路径。[L4D2 SDK](https://github.com/alliedmodders/hl2sdk/tree/ee978cde412bb8720453f1f89e5748ec1449a4b3) · [IPanel.h](https://raw.githubusercontent.com/alliedmodders/hl2sdk/f61c12390436451dbd2fe64362715ee9fc1cf1af/public/vgui/IPanel.h)

```bat
py -3 build_eight.py --scripting "path\to\sourcemod\scripting" --hooks-include "path\to\left4dhooks\scripting\include" --sdk "path\to\hl2sdk-l4d2" --output "build"
```

coop_autojoin.smx、coop_survivor_identity.smx 和 coop_team_status.smx 安装到房主游戏的 addons/sourcemod/plugins。coop_team_hud.dll 和配套的 plugin/addons/coop_team_hud.vdf 安装到所有玩家的 addons；其中 coop_team_hud.dll 与 coop_team_status.smx 同时负责将每位玩家本地的滑铲和搬起倒地队友的引擎按键掩码上报并按玩家隔离（避免房主改键覆盖队友），以及在第一人称滑铲时自动切至第三人称并在动作结束后切回第一人称。安装器会使用玩家自己的游戏文件生成面板资源（合入 local_2314785668.vpk）以及独立的低优先级配对袖口回退包（addons/coop_eight/arms_fallback.vpk）、核对 SHA-256，由 coop_team_hud.dll 在运行时将其挂载到所有工坊与本地模组 VPK 之后、官方 pak01_dir.vpk 之前。SourcePawn 构建会清理输出中的开发机调试路径。

v2026.12.10 同时在上述命令编译多物资、电锯、榴弹、狂热换弹锁与空中滑踢 SourcePawn 插件。房主安装生成的 SMX，客机安装 HUD DLL。多人各自的个人覆盖文件是 cfg/coop_user_keys.cfg。

在 MSVC 的 x86 命令行，可把 sources/mp3_decoder 目录中的源码用 cl /O2 /MT /Fe:pcm_decode.exe pcm_decode.c 重建。这只解码通过摘要校验的玩家本地 Steam 原声，不随发行归档任何音频或原版 VPK。
