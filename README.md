# L4D2 自用合作战役整合包

**v2026.12.09.1** 适用于 Windows Steam 版《求生之路 2》。房主与队友使用同一版即可开八人本地战役。全套有 73 个默认启用的本地模组，包含 B4B HUD、白点准星、个人命中反馈和枪械机瞄。安装后工坊订阅为零。 [正式发布页](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/tag/v2026.12.09.1) · [Steam 合集](https://steamcommunity.com/sharedfiles/filedetails/?id=3852395318)

## 安装

退出游戏，在拥有 App 550 的账号上保持 Steam 在线，下载并双击最新安装器即可。 [下载安装器](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Installer.cmd)

| 菜单 | 适用场景 |
|---|---|
| **1 安装全套 · 八人房主** | 创建本地房，也可以加入好友。Steam 启动项为 `-insecure +sv_setmax 31 -maxplayers 31`。 |
| **2 安装全套 · 仅作客机** | 加入好友的房间。Steam 启动项为 `-insecure`。 |
| **3 恢复首次安装前的备份** | 还原备份中的个人模组、配置、启动项和原有订阅。核对后输入 `RESTORE`。 |
| **4 恢复纯净原版** | 按本机 Steam 官方文件清单恢复游戏，清除当前账号的 App 550 工坊订阅、云配置、启动项以及游戏目录内的非原版内容，包括个人存档与截图。核对后输入 `VANILLA`。 |

选 1 或 2 后，安装器先联网确认最新正式版，再按所选方案核对本机文件内容、加载顺序、配置、工坊订阅和启动项。全部一致时提示已是最新版。只要有差异，输入 `RESET` 后，安装器会备份当前内容、清理旧模组与相关配置、从零部署，再读取游戏目录完成复核。房主和客机切换也走这一流程。备份位于 `%LOCALAPPDATA%\L4D2-Coop-Setup` 下，完成时会显示本轮快照路径。

安装器从 GitHub 正式版一次拉取锁定版本的本地模组封存包（约 85 MB，内含全部 73 项已定版模组及配置，不依赖工坊原件直链，免受上游作者更新导致的 404 断链），并在本地结合本机官方游戏资源生成队伍面板、袖口与命中反馈资源。配置包提供安装程序与基础配置；两个 ZIP 均可提前放到安装器同目录直接复用。每一份封存成员与成品均校验 SHA-256。安装前请为现有个人模组另预留足够的备份空间。 [配置包](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Coop-Pack.zip) · [本地模组封存包](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Mods-Bundle.zip) · [Agent 部署提示词](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Prompt.md)

## 和好友开房

1. 房主创建战役大厅，把服务器类型设为「本地服务器」，选图开始。默认四名生还者开局。第 5–8 位好友可以从 Steam 好友列表加入，进房后会自动进入生还者阵营。主动旁观后可输入 `!join` 归队。
2. 超过四人时补齐另一代角色，模型、头像、语音及第一人称袖口按角色显示；自行订阅的角色皮肤袖口始终自动优先于原版八人房配对袖口（即使后续新订阅也无需调整 `addonlist.txt`）。B4B HUD 将本人状态栏留在左下，队友在上方分两列显示，有人离开时收拢。右下保留武器栏。
3. 在「附加内容」关闭 B4B HUD 并重新进入战役，可使用原版风格的八人队伍面板，白点准星与个人命中反馈继续生效。

## 武器与动作

- **个人狂热**适用于主武器、手枪和普通近战，榴弹发射器与电锯除外。按 `Q` 或鼠标侧键 5 发动。持续 8 秒，射速或挥击速度为 1.35 倍。适用枪械锁定发动时的弹匣余量。结束后每把武器独立冷却 30 秒。
- 技能就绪、持续时间和冷却余时通过屏幕中下方居中的无框无图标动态文字气泡提示持有人（原版提示同款字体风格，略小字号，带淡入淡出动效），每条显示 2 秒；主副武器冷却就绪时无论是否持握均会提示。冷却中按技能键可查询余时。击杀提示与连跳气泡各自独立互不遮挡。
- **滑铲**默认使用左 Alt（可按各自本地配置修改，房主改键不会影响队友）。在第一人称下发动滑铲会自动切至第三人称过肩视角，滑铲动作结束后自动切回第一人称；原本已在第三人称下发动则保持第三人称不变。5 秒内可滑三次，第三次之后冷却 8 秒。起滑约 0.3 秒内按空格可接飞踢。
- 手枪、沙鹰、单喷、猎枪、军狙、Scout、AWP 和榴弹发射器支持按住左键持续开火。倒地时可按 3 切投掷物，获救后恢复原副武器。

## 常用键位

> 所有功能按键均严格按玩家各自本地配置生效（包括 `cfg/coop_friend_keys.cfg` 与 `ems/` 中的滑铲、搬起倒地队友、检视武器按键配置，以及 `!slide keybind` 聊天改键）；房主自行修改按键或配置文件不会覆盖加入房间的队友。

| 键位 | 功能 |
|---|---|
| `W / A / S / D`、`Ctrl`、`Shift` | 移动、蹲下、静步；面对矮墙或护栏按 `W + 空格` 翻越。 |
| `空格`、`左 Alt` | 跳跃／按住自动连跳；移动中短按 `左 Alt` 滑铲，起滑约 0.3 秒内按 `空格` 飞踢。 |
| `鼠标左 / 右键` | 左键开火（支持长按连射）、挥击或使用；右键连续推击。拿急救包时左键边走边自疗、右键治疗队友。 |
| `鼠标中键` | 点按切换普通枪第一人称机瞄；SG552、猎枪、军狙、Scout、AWP 沿用原生开镜；双手枪居中分列。 |
| `Z` / `C` | 按住向左／向右探身，松开回正。 |
| `V`、`侧键 4` | 进入过肩视角／切换第一与第三人称。房主第三人称持普通枪按住 `Shift + 中键` 可肩瞄。 |
| `F` | 按下切主武器，松开切副武器。 |
| `1–5`、`滚轮` | 选择装备或滚动切换武器。 |
| `Q`、`鼠标侧键 5` | 发动个人狂热或查询冷却。B 键留空。 |
| `R` | 换弹。第一人称满匣空闲时双按检视武器。 |
| `E`、`X` | `E` 交互、扶人、回收哨戒枪；对准倒地队友按 `X` 搬起，左键抛出、右键放下。 |
| `G`、`T` | `G` 丢弃当前武器或物品；`T` 短按标点，长按开标点轮盘。 |
| `J`、`H` | 开关手电、喷漆。 |
| `[`、`]`、`\` | 指令轮盘、问答轮盘、按住语音说话。 |
| `Y` / `U`、`Tab`、`M` | 全体／队伍聊天、记分板、切换队伍。 |
| `Esc`、`` ` ``、`F4`、`F5` | 暂停菜单、快速闲置、开发者控制台、截图（`K` 留空）。 |
| `F1 / F2 / F3` | 同意投票、反对投票、接受服务器连接提示。 |
| `F6 / F7 / F8 / F9 / F10` | 快捷管理指令（房主／管理员可用）：`F6` 穿墙飞行、`F7` 全队传送至身边、`F8` 扶起全体倒地队友、`F9` 复活全体阵亡队友、`F10` 全队回满血。 |
| `-` / `=`、`数字 1–9 / 0` | 打开中文管理员菜单，按编号选命令（`0` 为第十项）。 |

## 工坊收录清单

#### 一、功能与合作插件 · 59 项

| 工坊项目 | 简介与操作 |
|---|---|
| [Revive Boost](https://steamcommunity.com/sharedfiles/filedetails/?id=3576304760) | 被队友扶起后获得 5 秒移速加成。 |
| [AI Stagger Claw Fix VScript](https://steamcommunity.com/sharedfiles/filedetails/?id=2871020083)、[Glory Kill](https://steamcommunity.com/sharedfiles/filedetails/?id=3777098698) | 修复电脑特感硬直中仍能伤人的问题；残血特感发橙光时靠近，变红后推击或贴脸开枪可处决回血。 |
| [血量显示 MOD 修正增强版](https://steamcommunity.com/sharedfiles/filedetails/?id=3322300698) | 中文显示普感受伤数值与特感血条。 |
| [脚本mod文件前置](https://steamcommunity.com/sharedfiles/filedetails/?id=1965453299)、[自动连跳MOD](https://steamcommunity.com/sharedfiles/filedetails/?id=1961515847)、[连跳显示速度(气泡版)](https://steamcommunity.com/sharedfiles/filedetails/?id=3577533909) | 按住空格自动连跳，气泡显示连跳次数、速度与加速；房主输入 `!bhop` 切换全房开关。 |
| [Restore Checkpoint System v2](https://steamcommunity.com/sharedfiles/filedetails/?id=3704275281) | 沿途自动保存检查点，团灭可续档；聊天输入 `!rscp list` 查看，`!rscp restore previous` 回退一处。 |
| [Boomer death attracts commons](https://steamcommunity.com/sharedfiles/filedetails/?id=3806184599) | Boomer 死后吸引周围普通感染者 15 秒。 |
| [Smoker Tongue Cut Trainer & Timing Aid](https://steamcommunity.com/sharedfiles/filedetails/?id=3789560943) | Smoker 出舌时提示砍舌时机；控制台输 `scripted_user_func stcs_toggle` 可开关。 |
| [\[VSCRIPT\] Trailer-Accurate Tank](https://steamcommunity.com/sharedfiles/filedetails/?id=3663949926) | Tank 挥拳时同时击飞挡路的感染者。 |
| [移除受击跳跃冷却](https://steamcommunity.com/sharedfiles/filedetails/?id=3842832775) | 挨打后无需等待冷却即可立刻起跳。 |
| [Simple Wall & Object Climbing](https://steamcommunity.com/sharedfiles/filedetails/?id=3712601191) | 面对矮墙、护栏或低障碍，按住 `W` 再按空格翻越。 |
| [Wabisuke Shared Library](https://steamcommunity.com/sharedfiles/filedetails/?id=3636175261)、[Dropkick + Quick Slide](https://steamcommunity.com/sharedfiles/filedetails/?id=3654144966) | 移动中短按左 Alt 滑铲，起滑约 0.3 秒内按空格飞踢；每人 5 秒内可滑 3 次（第 3 铲仍可飞踢），之后冷却 8 秒，冷却中按 Alt 仅向本人显示余时。 |
| [取消幸存者碰撞(push)](https://steamcommunity.com/sharedfiles/filedetails/?id=3319861107) | 默认关闭队友互推，聊天输入 `/nudg` 可切换。 |
| [\[VScript\] Animation Fixer](https://steamcommunity.com/sharedfiles/filedetails/?id=3841737618) | 修复联机角色皮肤可能出现的 T 姿与拉伸。 |
| [\[脚本\] 玩家爬梯开枪](https://steamcommunity.com/sharedfiles/filedetails/?id=3253831949) | 爬梯停住时可举枪射击。 |
| [Ladder Animation Fix](https://steamcommunity.com/sharedfiles/filedetails/?id=3629419023)、[Sniper Bolt Animation VScript](https://steamcommunity.com/sharedfiles/filedetails/?id=3260360794)、[Third-person Empty Pistol Reload Fix script](https://steamcommunity.com/sharedfiles/filedetails/?id=3123223144) | 修正第三人称爬梯、Scout／AWP 拉栓与手枪空仓换弹动作。 |
| [ThirdPerson Flashlight Fix \[V3\] (LOCAL SERVERS ONLY)](https://steamcommunity.com/sharedfiles/filedetails/?id=2471880321)、[INSTANT_WORLDMODEL_TURNRATE](https://steamcommunity.com/sharedfiles/filedetails/?id=2863006488) | 修正过肩视角手电照射方向，让角色转身即时跟上准星。 |
| [Third Person Aim Fix \[Extend\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3628580986)、[Third Person Aim Fix \[Type C\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3647734754) | 修正本地房主的第三人称弹道与蹲姿视野，第三人称持普通枪按住 `Shift + 中键` 肩瞄。 |
| [\[Vscript\] Keep Primary on Empty Ammo](https://steamcommunity.com/sharedfiles/filedetails/?id=3845148587) | 主武器打空仍可切回，附带低弹量、空仓与空击提示音。 |
| [Keep Ammo On Reload VScript](https://steamcommunity.com/sharedfiles/filedetails/?id=3335801601) | 步枪、冲锋枪与狙击枪手动换弹时保留弹匣余弹。 |
| [Refill M60 and Grenade Launcher From Ammo Piles](https://steamcommunity.com/sharedfiles/filedetails/?id=3480207636) | M60 与榴弹发射器可对弹药堆按 `E` 补弹；M60 将要打空时自动切枪。 |
| [Rocket Jumping \[VSCRIPT\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3800907431) | 持榴弹发射器朝脚下跳射实现火箭跳。 |
| [Admin Menu 简体中文](https://steamcommunity.com/sharedfiles/filedetails/?id=769926798)、[Admin System](https://steamcommunity.com/sharedfiles/filedetails/?id=214630948) | 管理员按 `-` 或 `=` 打开中文管理菜单，按数字执行命令。 |
| [\[VScript\] Droppable Weapons and Items](https://steamcommunity.com/sharedfiles/filedetails/?id=3781111297) | 按 `G` 丢弃当前武器或物品，最后一把武器受保护。 |
| [【L4D2】战役8人插件](https://steamcommunity.com/sharedfiles/filedetails/?id=2410233860) | 配合房主端组件开放 8 人战役槽位，观察席输入 `!join` 上场。 |
| [去除队友伤害 No Friendly Fire](https://steamcommunity.com/sharedfiles/filedetails/?id=3138124345) | 关闭枪械与近战友伤，降低火焰和爆炸友伤。 |
| [Grab and carry incapacitated survivors!](https://steamcommunity.com/sharedfiles/filedetails/?id=3731722570) | 对准倒地队友按 `X` 搬起，左键抛出、右键放下。 |
| [Survivor Crawling](https://steamcommunity.com/sharedfiles/filedetails/?id=1424839258) | 倒地后仍可缓慢爬行。 |
| [Use Grenades While Incapped](https://steamcommunity.com/sharedfiles/filedetails/?id=3423884475) | 倒地按 `3` 切投掷物；副槽近战或电锯暂换手枪，获救后归还原武器和电锯余油。 |
| [Contextual Ping System](https://steamcommunity.com/sharedfiles/filedetails/?id=2638628508) | `T` 短按标点，长按开标点轮盘，全队共享标记。 |
| [Chainsaw Antidrop](https://steamcommunity.com/sharedfiles/filedetails/?id=3560760655)、[Simple Chainsaw Refuel Script](https://steamcommunity.com/sharedfiles/filedetails/?id=3467703130) | 电锯快没油时自动切枪，持锯对普通红油桶按右键加油。 |
| [Melee Radius Stagger](https://steamcommunity.com/sharedfiles/filedetails/?id=3644260696)、[Melee weapon increased ragdoll knockback](https://steamcommunity.com/sharedfiles/filedetails/?id=3246980935) | 近战可震退周边普感，击杀时大幅击飞尸体。 |
| [Infinite Shove](https://steamcommunity.com/sharedfiles/filedetails/?id=1424724370) | 右键无限连续推击。 |
| [Survivors Progress](https://steamcommunity.com/sharedfiles/filedetails/?id=2314785668) | 显示全队当前关卡的路程进度，并在安装时结合本机游戏资源附加 8 人队伍面板控件（角色袖口适配独立低优先级挂载，不遮挡玩家自订角色皮肤袖口）。 |
| [物品高亮（原版材质）Glow Item(Default Textures)](https://steamcommunity.com/sharedfiles/filedetails/?id=3003460579) | 原版材质的医疗、弹药和投掷物在暗处发亮易识别。 |
| [Riot Shield Unlocker](https://steamcommunity.com/sharedfiles/filedetails/?id=1827847412) | 解锁支持地图中的防暴盾近战。玩《黄昏时刻：后传》等自带专属近战的第三方图若遇近战缺失，全队在「附加内容」暂时取消勾选并重启游戏即可。 |
| [更多生还者AI功能](https://steamcommunity.com/sharedfiles/filedetails/?id=1968764163) | 强化电脑队友救援、分药与投掷物能力，房主输入 `!botmenu` 可调。 |
| [个人狂热与军狙强化](https://steamcommunity.com/sharedfiles/filedetails/?id=3842345920) | 长按左键连射 + 按 `Q` 或侧键 5 发动 8 秒个人狂热，枪械及普通近战统一冷却 30 秒（榴弹与电锯除外）。 |
| [检视武器 \[VScript\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3566800973) | 第一人称满匣空闲时双按 `R` 检视武器。 |
| [命中反馈 \[VScript\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3612420662)、[高清动态击杀反馈(HD dynamic Hitmarker)](https://steamcommunity.com/sharedfiles/filedetails/?id=3625063668) | 腰射与开镜的命中、爆头、击杀图标与音效均只提示射手本人。 |
| [Left 4 Meow](https://steamcommunity.com/sharedfiles/filedetails/?id=3829022697) | 真人加入本地房生还者队伍后自动获得可背医疗物资的猫；`!catbye` 隐藏，`!cat` 召回。 |
| [Tf2 Sentry Gun](https://steamcommunity.com/sharedfiles/filedetails/?id=3828748697) | 部署高爆／燃烧弹药包分别架起普通／迷你哨戒枪；放置前右键旋转，近战可维护，长按 `E` 约 3 秒回收。 |
| [Lib Collections](https://steamcommunity.com/sharedfiles/filedetails/?id=3426183287)、[Scripted Mode Hooks Loader](https://steamcommunity.com/sharedfiles/filedetails/?id=3426183582)、[No Revive Interrupt](https://steamcommunity.com/sharedfiles/filedetails/?id=3506353460)、[Freely Healing](https://steamcommunity.com/sharedfiles/filedetails/?id=3466220150) | 持续按 `E` 扶人时倒地者受击保留进度；急救包左键自疗、右键疗友，自动切第三人称边走边包扎。 |
| [Manacat Common Library](https://steamcommunity.com/sharedfiles/filedetails/?id=213445426)、[\[辅助\] 安全屋回血 / Checkpoint Heal](https://steamcommunity.com/sharedfiles/filedetails/?id=2294680496) | 过安全屋时为低实血生还者补血并清除倒地次数（例如 20 实血过章可恢复至 60）。 |

#### 二、沉浸感与视听 · 8 项

| 工坊项目 | 简介与操作 |
|---|---|
| [\[Improved\] Headshot Feedback Effect](https://steamcommunity.com/sharedfiles/filedetails/?id=2582265366) | 增加身体命中与爆头血花（击杀音效统一由个人命中反馈负责）。 |
| [Zombie no cam shake](https://steamcommunity.com/sharedfiles/filedetails/?id=2848125719)、[移除机器人射击你时造成的屏幕晃动 \[VScript\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3233665119) | 去除感染者命中与电脑队友穿射时的镜头剧烈抖动。 |
| [【粒子特效版】 Spitter酸液真实伤害范围修复](https://steamcommunity.com/sharedfiles/filedetails/?id=3806318059) | 让 Spitter 酸液特效范围贴合实际伤害圈。 |
| [Stronger Flashlight](https://steamcommunity.com/sharedfiles/filedetails/?id=2478222952) | 增强玩家自己的手电照明。 |
| [Unrecord Redesigned](https://steamcommunity.com/sharedfiles/filedetails/?id=3809533666) | 持枪惯性、横移倾斜与左右探身；第一人称中键切换普通枪机瞄，五种自带镜的枪沿用原版镜。 |
| [White Dot Crosshair](https://steamcommunity.com/sharedfiles/filedetails/?id=2907351748) | 屏幕中央显示简洁的黑边白点准星。 |
| [B4B Modified HUD & UI（自用改版）](https://steamcommunity.com/sharedfiles/filedetails/?id=3229160997) | 本地化集成 B4B 状态栏，附带自研双列八人队伍面板适配、白点准星与个人命中反馈兼容补丁。 |

#### 三、挑战性 · 6 项

| 工坊项目 | 简介与操作 |
|---|---|
| [Improved Infecteds \[ UPDATE 2.0 \]](https://steamcommunity.com/sharedfiles/filedetails/?id=3447827348) | 全面强化六种特感以及 Tank、Witch 的行动与技能。 |
| [Special Infected Attacking More Frequently 2.0](https://steamcommunity.com/sharedfiles/filedetails/?id=3438924859) | 简单／普通／高级与专家的特感刷新间隔分别缩短至 20／15／10 秒（改难度后建议重开当前章节）。 |
| [普通感染者默认上限 100](https://steamcommunity.com/sharedfiles/filedetails/?id=3548015440) | 默认同屏普通感染者上限提升至 100，地图或事件自带上限优先。 |
| [Gunshots Attract Hordes](https://steamcommunity.com/sharedfiles/filedetails/?id=3347919027) | 开火按武器累积噪音，达到阈值会引来尸潮。 |
| [Better Reserve Ammo](https://steamcommunity.com/sharedfiles/filedetails/?id=3313363046) | 提高步枪、冲锋枪、单喷、连喷、猎枪与狙击枪的备弹上限。 |
| [主弹匣1.5倍子弹（Weapon magazine 1.5x）](https://steamcommunity.com/sharedfiles/filedetails/?id=2848399287) | 多数枪械弹匣容量扩至 1.5 倍（例如 AK 60 发、军狙 45 发）。 |


## 来源与署名

工坊模组与素材归各自作者所有。全部 73 项锁定版本模组均由 GitHub 正式版 `L4D2-Mods-Bundle.zip` 统一封存分发，并在玩家电脑上结合本机官方游戏文件生成队伍面板、袖口与命中反馈资源（不二次分发官方游戏素材）。

房主框架与依赖来自 AlliedModders 的[Metamod:Source](https://github.com/alliedmodders/metamod-source/releases/tag/1.12.0.1225) 与 [SourceMod](https://github.com/alliedmodders/sourcemod/releases/tag/1.12.0.7246)、[lakwsh 的 L4DToolZ](https://github.com/lakwsh/l4dtoolz/releases/tag/2.5.1)、[SilvDev 的 Left4DHooks](https://github.com/SilvDev/Left4DHooks/tree/f90ae5e62228e0b7baf12cda922e3fd40db844f4)、[HarryPotter 等作者的 MultiSlots / CreateSurvivorBot](https://github.com/fbef0102/L4D1_2-Plugins/tree/b570e9efd9534ea8822f6fc7909704b4ee8fcdf2)；SCAR 连发时序参考 [Weapon Handling API](https://github.com/LuxLuma/Weapon_Handling_API)。本仓库附带全部自研适配源码与对应开源许可。
