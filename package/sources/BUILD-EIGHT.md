# 构建八人房组件

在 Windows 的 **x86 Native Tools Command Prompt for Visual Studio** 中运行。安装 Python 3、MSVC 的 x86 C++ 工具及 Windows SDK。另准备以下上游源码或工具。

- SourceMod 1.12.0.7246 的 Windows 版提供 spcomp.exe 与标准 include。[SourceMod 发布页](https://github.com/alliedmodders/sourcemod/releases/tag/1.12.0.7246)
- 使用本发行版固定的 Left4DHooks 的 sourcemod/scripting/include 目录，其中包含 left4dhooks.inc。[Left4DHooks 源码](https://github.com/SilvDev/Left4DHooks/tree/f90ae5e62228e0b7baf12cda922e3fd40db844f4/sourcemod/scripting/include)
- 使用 AlliedModders 的 L4D2 SDK，包括 public 目录与 lib/public 中的 32 位 tier1、tier0、vstdlib 导入库。构建脚本单独取得一个兼容的 IPanel 接口声明，并核对其 SHA-256。离线构建可传入同一文件的路径。[L4D2 SDK](https://github.com/alliedmodders/hl2sdk/tree/ee978cde412bb8720453f1f89e5748ec1449a4b3) · [IPanel.h](https://raw.githubusercontent.com/alliedmodders/hl2sdk/f61c12390436451dbd2fe64362715ee9fc1cf1af/public/vgui/IPanel.h)

```bat
py -3 build_eight.py --scripting "path\to\sourcemod\scripting" --hooks-include "path\to\left4dhooks\scripting\include" --sdk "path\to\hl2sdk-l4d2" --output "build"
```

coop_autojoin.smx、coop_survivor_identity.smx 和 coop_team_status.smx 安装到房主游戏的 addons/sourcemod/plugins。coop_team_hud.dll 和配套的 plugin/addons/coop_team_hud.vdf 安装到所有玩家的 addons。安装器会使用玩家自己的游戏文件生成面板资源、核对 SHA-256，并将其纳入对应本地 VPK 的校验。SourcePawn 构建会清理输出中的开发机调试路径。
