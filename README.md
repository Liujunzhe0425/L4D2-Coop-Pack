# L4D2 自用合作战役整合包

**v2026.12.12** 适用于 Windows Steam 版《求生之路 2》。八人本地战役请让房主与队友使用同一版。全套有 70 个默认启用的本地模组，包含 B4B HUD、白点准星、个人命中反馈和枪械机瞄。不要求订阅工坊，也不会改动已有订阅。 [正式发布页](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/tag/v2026.12.12) · [Steam 合集](https://steamcommunity.com/sharedfiles/filedetails/?id=3852395318)

## 当前可能存在的问题

1. 管理员菜单有时候还是会被左边的队友状态栏挡住，下面几项看不清。
2. 手持部分近战武器的时候，会多出一条横线，和白点准星叠在一起。拿着投掷物、药片和急救包的时候也有这个情况。
3. 从检查点重生后，有时候单手枪会莫名其妙变成双持手枪。
4. 极少数情况下，准星会乱飘、乱抖，不跟手。第一人称和第三人称都遇到过，第三人称更多一些，过一会儿又会自己恢复。
5. 非房主用手枪长按连射的时候，有时候前几发有声音，后面还在扣子弹，枪声却没了。单手枪、双持手枪和军狙都遇到过，房主这边暂时没遇到。
6. 房主有一次拿着单喷，弹匣却显示七八十发，备弹有 800 发，看着像是把冲锋枪的弹量带过来了。同房的其他人没遇到。复测时木喷、铁喷满弹都是 12/120，冲锋枪是 75/800。换枪、补弹、倒地获救、接管人机、检查点重生和过图都没复现，暂时不清楚是显示错了，还是真能打这么多发。
7. 同一个房间里，房主的手电能照亮一大片，非房主的手电有时候还是原版那么小一圈。
8. 八人房里，人机偶尔会在安全屋里卡住一会儿。
9. 处决特感的时候，有一部分血花特效可能显示不出来。
10. 过安全屋切到下一关时，控制台里出现过一次 `manacatLib` 报错，当时能正常进下一关。
11. 测试时反复用游戏自带的录音功能，房主和非房主都碰到过结束录音后闪退。正常游玩时这次没遇到，暂时不确定和整合包有没有关系。

## 安装

退出游戏，在拥有 App 550 的账号上保持 Steam 在线，下载并双击最新安装器即可。 [下载安装器](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Installer.cmd)

| 菜单 | 适用场景 |
|---|---|
| **1 安装全套 · 八人房主** | 创建本地房，也可以加入好友。建议添加 Steam 启动项 `-insecure +sv_setmax 31 -maxplayers 31`。 |
| **2 安装全套 · 仅作客机** | 加入好友的房间。建议添加 Steam 启动项 `-insecure`。 |
| **3 恢复首次安装前的备份** | 还原备份中的个人模组、配置、启动项和原有订阅。核对后输入 `RESTORE`。 |
| **4 恢复纯净原版** | 按本机 Steam 官方文件清单恢复游戏，清除当前账号的 App 550 工坊订阅、云配置、启动项以及游戏目录内的非原版内容，包括个人存档与截图。核对后输入 `VANILLA`。 |

选 1 或 2 会从 GitHub 取校验过的新版配置、固定版本的模组底包与自有设置；先在准备目录重建，再更新游戏。保留个人皮肤、模组、配置、启用开关、Steam 云、订阅与启动项；同名但来源不明的插件或模组会触发保护。同版本 SourceMod 框架已在运行中更新的官方 gamedata 保持原样，不会被发行副本降级覆盖。请保留输出的回滚备份路径。

从 GitHub 获取[配置包](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Coop-Pack.zip)、[自有设置封存包](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Mods-Bundle.zip)与[部署提示词](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Prompt.md)。70 项模组从 GitHub 已封存的 v2026.12.09.1 固定底包取得，按固定摘要在本机重建；不请求工坊原作者页面、Steam Workshop 或其 CDN。最终成品见 [版本锁](https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/latest/download/L4D2-Version-Lock.json)。不打包、下载或订阅个人武器／角色皮肤及皮肤合集。

## 个人换键

1. Steam 游戏库 → 右键《求生之路 2》→ 管理 → 浏览本地文件。
2. 用记事本打开 `left4dead2/cfg/coop_user_keys.cfg`。按 `F4` 打开控制台，用 `bind p` 确认 P 没有绑定，再在文件末尾加两行（示例把检视从 X 移到 P）：
   ```cfg
   unbind "x"
   bind "p" "scripted_user_func iw_key_pressed,1"
   ```
3. 重启游戏，或在控制台输入 exec coop_user_keys.cfg 立即应用。搬运使用 `+walk`，HUD 使用 `coop_toggle_hud`，换弹保留 `+reload`（技能锁针对换弹命令，不是物理 R 键）。不要直接改受管的 `coop_friend_keys.cfg`，也不要覆盖移动、互动或技能等已有绑定。客机在自己电脑设置，不需要改房主文件。

## 本版变化 · 相比 v2026.12.11.2

### 操作与武器
- 倒地时，滚轮可在副武器、土制炸弹、燃烧瓶和胆汁之间双向循环，自动跳过没带的物品。数字 3 仍可用；投掷仍以实际离手为扣除时机。
- 榴弹发射器恢复原生换弹，弹匣 4 发。离弹药堆够近按 E，不论手上拿什么，主武器榴弹的弹匣加备弹补到 44 发；不会直接填弹匣。备弹不够时只装现有弹药。满匣补给为 4/40，空匣补给为 0/44；右侧装备栏沿用其他主武器的原生双行弹量显示。禁用特种弹的规则保留，移除整合包内的榴弹火箭跳。
- 电锯仍在携带时后台补油，无论拿在手上或收起；从空到满调整为 8 分钟，推油立即补满。油量不足 5% 时按实际剩余时间提示。
- 调整非房主使用木喷、铁喷长按续射时的触发时序。

### 动作与 HUD
- 滑铲最多存 3 次，每 6 秒回 1 次。滑铲加飞踢只扣 1 次，继续使用不会重置正在恢复的那一格。
- 右上速度数字下方新增三格充能条，不显示倒计时，随 K 和战斗 HUD 一起开关。用完再次尝试时，显示 1 秒无框提示「滑铲的充能点不足」。

- 管理员菜单置于战斗 HUD 前方。
- 区分接受队友治疗与倒地被救起的进度提示，不改变治疗动作和耗时。

### 检查点
- 一章内所有检查点共用 3 次重开机会。每次检查点恢复在队伍聊天显示次数，第 3 次预告下次回到本章起点。第 4 次从安全屋按本章首次进入时的状态重玩，并将本章次数清零；换章也独立从零计数。
- 检查点快照中存活或倒地的队友恢复记录的实血、虚血、装备、物资和弹药；已死亡的队友复活时获得初始血量和基础装备，不继承死前负载。



## 和好友开房

1. 房主创建战役大厅，把服务器类型设为「本地服务器」，选图开始。默认四名生还者开局。第 5–8 位好友可以从 Steam 好友列表加入，进房后会自动进入生还者阵营。主动旁观后可输入 `!join` 归队。
2. 超过四人时补齐另一代角色，模型、头像、语音及第一人称袖口按角色显示；自行订阅的角色皮肤袖口始终自动优先于原版八人房配对袖口（即使后续新订阅也无需调整 `addonlist.txt`）。B4B HUD 将本人状态栏留在左下，队友在上方分两列显示，有人离开时收拢。右下保留武器栏。
3. 在「附加内容」关闭 B4B HUD 并重新进入战役，可使用原版风格的八人队伍面板，白点准星与个人命中反馈继续生效。

## 武器与动作

- **个人狂热**适用于主武器、手枪和普通近战，榴弹发射器与电锯除外。按 `Q` 或鼠标侧键 5 发动。持续 8 秒，射速或挥击速度为 1.35 倍。适用枪械锁定发动时的弹匣余量。结束后每把武器独立冷却 30 秒。
- 技能就绪、持续时间和冷却余时通过屏幕中下方居中的无框无图标动态文字气泡提示持有人（原版提示同款字体风格，略小字号，带淡入淡出动效），每条显示 2 秒；主副武器冷却就绪时无论是否持握均会提示。冷却中按技能键可查询余时。击杀提示与连跳气泡各自独立互不遮挡。
- **滑铲**默认使用左 Alt（可按各自本地配置修改，房主改键不会影响队友）。在第一人称下发动滑铲会自动切至第三人称过肩视角，滑铲动作结束后自动切回第一人称；原本已在第三人称下发动则保持第三人称不变。最多 3 次，未满时每 6 秒恢复 1 次；起滑和接飞踢共扣 1 次。起滑约 0.3 秒内按空格可接飞踢。
- 手枪、狙击枪和四种霰弹枪均可长按左键续射，轻点不会额外续射；SCAR 仍保留原版三发点射。霰弹枪在常态和狂热中都遵循实际射速、泵动与弹量，不再出现只播放动画和弹孔的假射。 狂热期间不响应换弹，平时按原版换弹。人机不主动部署燃烧／高爆弹药包，榴弹发射器和 M60 不能从已部署的高爆或燃烧弹药包获得升级弹；普通适用武器照常拾取。倒地时可按 3 切投掷物，或滚轮在副武器与已带投掷物之间双向循环；获救后恢复原副武器。

## 常用键位

> 换键请编辑自己的 left4dead2/cfg/coop_user_keys.cfg，这个文件最后加载且升级保留。房主与客机都在自己电脑设置。

| 键位 | 功能 |
|---|---|
| `W / A / S / D`、`Ctrl`、`Shift` | 移动、蹲下、静步；地面面对矮墙按 `W + 空格`；空中面对合适边缘时松开再按一次空格。 |
| `空格`、`左 Alt` | 跳跃／按住自动连跳；移动中短按 `左 Alt` 滑铲，起滑约 0.3 秒内按 `空格` 飞踢。 |
| `鼠标左 / 右键` | 左键开火、挥击或使用；鼠标左键可长按续射；右键连续推击。拿急救包时左键边走边自疗、右键治疗队友。 |
| `鼠标中键` | 点按切换普通枪第一人称机瞄；SG552、猎枪、军狙、Scout、AWP 沿用原生开镜；双手枪居中分列。 |
| `Z` / `C` | 按住向左／向右探身，松开回正。 |
| `V`、`侧键 4` | 进入过肩视角／切换第一与第三人称。房主第三人称持普通枪按住 `Shift + 中键` 可肩瞄。 |
| `F` | 按下切主武器，松开切副武器。 |
| 1–2、3/4/5、滚轮 | 1/2 选武器；3/4/5 循环携带的投掷物、大型物资、小型物资。只有真实拾取才显示拾取图标。 |
| `Q`、`鼠标侧键 5` | 发动个人狂热或查询冷却。 |
| R | 换弹，无双击动作；狂热期间不换弹也不会播放换弹动画。 |
| X | 单按检视武器。 |
| K | 战斗 HUD 显隐；切换过场或死亡时同步隐藏。 |
| E、B | E 交互、扶人、回收哨戒枪；对准可搬运的倒地队友短按 B 搬起，松开 B 不放下，左键抛出、右键放下。 |
| `G`、`T` | `G` 丢弃当前武器或物品；`T` 短按标点，长按开标点轮盘。 |
| `J`、`H` | 开关手电、喷漆。 |
| `[`、`]`、`\` | 指令轮盘、问答轮盘、按住语音说话。 |
| `Y` / `U`、`Tab`、`M` | 全体／队伍聊天、记分板、切换队伍。 |
| `Esc`、`` ` ``、`F4`、`F5` | 暂停菜单、快速闲置、开发者控制台、截图。 |
| `F1 / F2 / F3` | 同意投票、反对投票、接受服务器连接提示。 |
| `F6 / F7 / F8 / F9 / F10` | 快捷管理指令（房主／管理员可用）：`F6` 穿墙飞行、`F7` 全队传送至身边、`F8` 扶起全体倒地队友、`F9` 复活全体阵亡队友、`F10` 全队回满血。 |
| `-` / `=`、`数字 1–9 / 0` | 打开中文管理员菜单，按编号选命令（`0` 为第十项）。 |

## 工坊收录清单

#### 一、功能与合作插件 · 57 项

| 工坊项目 | 简介与操作 |
|---|---|
| [Revive Boost](https://steamcommunity.com/sharedfiles/filedetails/?id=3576304760) | 被队友扶起后获得 5 秒移速加成。 |
| [AI Stagger Claw Fix VScript](https://steamcommunity.com/sharedfiles/filedetails/?id=2871020083)、[Glory Kill](https://steamcommunity.com/sharedfiles/filedetails/?id=3777098698) | 修复电脑特感硬直中仍能伤人的问题；残血特感发橙光时靠近，变红后推击或贴脸开枪可处决回血。 |
| [血量显示 MOD 修正增强版](https://steamcommunity.com/sharedfiles/filedetails/?id=3322300698) | 中文显示普感受伤数值与特感血条。 |
| [脚本mod文件前置](https://steamcommunity.com/sharedfiles/filedetails/?id=1965453299)、[自动连跳MOD](https://steamcommunity.com/sharedfiles/filedetails/?id=1961515847)、[连跳显示速度(气泡版)](https://steamcommunity.com/sharedfiles/filedetails/?id=3577533909) | 按住空格自动连跳，气泡显示连跳次数、速度与加速；房主输入 `!bhop` 切换全房开关。 |
| [Restore Checkpoint System v2](https://steamcommunity.com/sharedfiles/filedetails/?id=3704275281) | 沿途自动保存检查点。本章第 4 次重开回安全屋并清零。 |
| [Boomer death attracts commons](https://steamcommunity.com/sharedfiles/filedetails/?id=3806184599) | Boomer 死后吸引周围普通感染者 15 秒。 |
| [Smoker Tongue Cut Trainer & Timing Aid](https://steamcommunity.com/sharedfiles/filedetails/?id=3789560943) | Smoker 出舌时提示砍舌时机；控制台输 `scripted_user_func stcs_toggle` 可开关。 |
| [\[VSCRIPT\] Trailer-Accurate Tank](https://steamcommunity.com/sharedfiles/filedetails/?id=3663949926) | Tank 挥拳时同时击飞挡路的感染者。 |
| [移除受击跳跃冷却](https://steamcommunity.com/sharedfiles/filedetails/?id=3842832775) | 挨打后无需等待冷却即可立刻起跳。 |
| [Simple Wall & Object Climbing](https://steamcommunity.com/sharedfiles/filedetails/?id=3712601191) | 地面仍是 `W + 空格`；空中面对接近当前人物高度的可攀边缘，再按一次空格。第一人称自动切第三人称，攀爬结束恢复；原本就是第三人称则不改变。 |
| [Wabisuke Shared Library](https://steamcommunity.com/sharedfiles/filedetails/?id=3636175261)、[Dropkick + Quick Slide](https://steamcommunity.com/sharedfiles/filedetails/?id=3654144966) | 移动中短按左 Alt 滑铲，起滑约 0.3 秒内按空格飞踢；每人最多 3 次，未满时每 6 秒恢复 1 次。滑铲接飞踢共扣 1 次。 |
| [取消幸存者碰撞(push)](https://steamcommunity.com/sharedfiles/filedetails/?id=3319861107) | 默认关闭队友互推，聊天输入 `/nudg` 可切换。 |
| [\[VScript\] Animation Fixer](https://steamcommunity.com/sharedfiles/filedetails/?id=3841737618) | 修复联机角色皮肤可能出现的 T 姿与拉伸。 |
| [\[脚本\] 玩家爬梯开枪](https://steamcommunity.com/sharedfiles/filedetails/?id=3253831949) | 爬梯停住时可举枪射击。 |
| [Ladder Animation Fix](https://steamcommunity.com/sharedfiles/filedetails/?id=3629419023)、[Sniper Bolt Animation VScript](https://steamcommunity.com/sharedfiles/filedetails/?id=3260360794)、[Third-person Empty Pistol Reload Fix script](https://steamcommunity.com/sharedfiles/filedetails/?id=3123223144) | 修正第三人称爬梯、Scout／AWP 拉栓与手枪空仓换弹动作。 |
| [ThirdPerson Flashlight Fix \[V3\] (LOCAL SERVERS ONLY)](https://steamcommunity.com/sharedfiles/filedetails/?id=2471880321)、[INSTANT_WORLDMODEL_TURNRATE](https://steamcommunity.com/sharedfiles/filedetails/?id=2863006488) | 修正过肩视角手电照射方向，让角色转身即时跟上准星。 |
| [Third Person Aim Fix \[Extend\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3628580986)、[Third Person Aim Fix \[Type C\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3647734754) | 修正本地房主的第三人称弹道与蹲姿视野，第三人称持普通枪按住 `Shift + 中键` 肩瞄。 |
| [\[Vscript\] Keep Primary on Empty Ammo](https://steamcommunity.com/sharedfiles/filedetails/?id=3845148587) | 主武器打空仍可切回，附带低弹量、空仓与空击提示音。 |
| [Keep Ammo On Reload VScript](https://steamcommunity.com/sharedfiles/filedetails/?id=3335801601) | 步枪、冲锋枪与狙击枪手动换弹时保留弹匣余弹。 |
| [Refill M60 and Grenade Launcher From Ammo Piles](https://steamcommunity.com/sharedfiles/filedetails/?id=3480207636) | M60 与榴弹发射器可对弹药堆按 `E` 补弹；M60 将要打空时自动切枪。 |
| [Admin Menu 简体中文](https://steamcommunity.com/sharedfiles/filedetails/?id=769926798)、[Admin System](https://steamcommunity.com/sharedfiles/filedetails/?id=214630948) | 管理员按 `-` 或 `=` 打开中文管理菜单，按数字执行命令。 |
| [\[VScript\] Droppable Weapons and Items](https://steamcommunity.com/sharedfiles/filedetails/?id=3781111297) | 按 `G` 丢弃当前武器或物品，最后一把武器受保护。 |
| [【L4D2】战役8人插件](https://steamcommunity.com/sharedfiles/filedetails/?id=2410233860) | 配合房主端组件开放 8 人战役槽位，观察席输入 `!join` 上场。 |
| [去除队友伤害 No Friendly Fire](https://steamcommunity.com/sharedfiles/filedetails/?id=3138124345) | 关闭枪械与近战友伤，降低火焰和爆炸友伤。 |
| [Grab and carry incapacitated survivors!](https://steamcommunity.com/sharedfiles/filedetails/?id=3731722570) | 对准倒地队友按 `B` 搬起，左键抛出、右键放下。 |
| [Survivor Crawling](https://steamcommunity.com/sharedfiles/filedetails/?id=1424839258) | 倒地后仍可缓慢爬行。 |
| [Use Grenades While Incapped](https://steamcommunity.com/sharedfiles/filedetails/?id=3423884475) | 倒地按 `3` 切投掷物；副槽近战或电锯暂换手枪，获救后归还原武器和电锯余油。 |
| [Contextual Ping System](https://steamcommunity.com/sharedfiles/filedetails/?id=2638628508) | `T` 短按标点，长按开标点轮盘，全队共享标记。 |
| [Simple Chainsaw Refuel Script](https://steamcommunity.com/sharedfiles/filedetails/?id=3467703130) | 电锯保留耗油及油桶右键加油；起锯缩短由本包自研功能提供。 |
| [Melee Radius Stagger](https://steamcommunity.com/sharedfiles/filedetails/?id=3644260696)、[Melee weapon increased ragdoll knockback](https://steamcommunity.com/sharedfiles/filedetails/?id=3246980935) | 近战可震退周边普感，击杀时大幅击飞尸体。 |
| [Infinite Shove](https://steamcommunity.com/sharedfiles/filedetails/?id=1424724370) | 右键无限连续推击。 |
| [Survivors Progress](https://steamcommunity.com/sharedfiles/filedetails/?id=2314785668) | 显示全队当前关卡的路程进度，并在安装时结合本机游戏资源附加 8 人队伍面板控件（角色袖口适配独立低优先级挂载，不遮挡玩家自订角色皮肤袖口）。 |
| [物品高亮（原版材质）Glow Item(Default Textures)](https://steamcommunity.com/sharedfiles/filedetails/?id=3003460579) | 原版材质的医疗、弹药和投掷物在暗处发亮易识别。 |
| [Riot Shield Unlocker](https://steamcommunity.com/sharedfiles/filedetails/?id=1827847412) | 解锁支持地图中的防暴盾近战。玩《黄昏时刻：后传》等自带专属近战的第三方图若遇近战缺失，全队在「附加内容」暂时取消勾选并重启游戏即可。 |
| [更多生还者AI功能](https://steamcommunity.com/sharedfiles/filedetails/?id=1968764163) | 强化电脑队友救援、分药与投掷物能力，房主输入 `!botmenu` 可调。 |
| [个人狂热与军狙强化](https://steamcommunity.com/sharedfiles/filedetails/?id=3842345920) | 按 `Q` 或侧键 5 发动 8 秒个人狂热，枪械及普通近战统一冷却 30 秒（榴弹与电锯除外）。 |
| [检视武器 \[VScript\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3566800973) | 按 X 检视武器；不再和换弹共用按键。 |
| [命中反馈 \[VScript\]](https://steamcommunity.com/sharedfiles/filedetails/?id=3612420662)、[高清动态击杀反馈(HD dynamic Hitmarker)](https://steamcommunity.com/sharedfiles/filedetails/?id=3625063668) | 腰射与开镜的命中、爆头、击杀图标与音效均只提示射手本人。 |
| [Tf2 Sentry Gun](https://steamcommunity.com/sharedfiles/filedetails/?id=3828748697) | 部署高爆／燃烧弹药包分别架起普通／迷你哨戒枪；放置前右键旋转，近战可维护，全队可同时放一座普通和一座迷你；同类型重复部署不消耗包，尝试者会在屏幕中上方看到两秒提示。对准自己的炮台长按 `E` 两秒回收。 |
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
| [普通感染者默认上限 120](https://steamcommunity.com/sharedfiles/filedetails/?id=3548015440) | 默认同屏普通感染者上限为 120；地图或事件的独立设定优先，不改变特感和尸潮刷新。 |
| [Gunshots Attract Hordes](https://steamcommunity.com/sharedfiles/filedetails/?id=3347919027) | 开火按武器累积噪音，达到阈值会引来尸潮。 |
| [Better Reserve Ammo](https://steamcommunity.com/sharedfiles/filedetails/?id=3313363046) | 提高步枪、冲锋枪、单喷、连喷、猎枪与狙击枪的备弹上限。 |
| [主弹匣1.5倍子弹（Weapon magazine 1.5x）](https://steamcommunity.com/sharedfiles/filedetails/?id=2848399287) | 多数枪械弹匣容量扩至 1.5 倍（例如 AK 60 发、军狙 45 发）。 |


## 来源与署名

工坊模组与素材归各自作者所有。GitHub 正式版 `L4D2-Mods-Bundle.zip` 封存新版可分发设置。第三方 VPK 使用 GitHub v2026.12.09.1 已有底包，固定 tag、commit 和 SHA-256；按本版补丁在本机确定性重建，最终摘要见本版版本锁。原版模型、袖口回退、图标从本机正版 Steam 游戏文件生成，不在新版重新上传第三方 VPK、官方游戏素材或私人皮肤。

房主框架与依赖来自 AlliedModders 的[Metamod:Source](https://github.com/alliedmodders/metamod-source/releases/tag/1.12.0.1225) 与 [SourceMod](https://github.com/alliedmodders/sourcemod/releases/tag/1.12.0.7246)、[lakwsh 的 L4DToolZ](https://github.com/lakwsh/l4dtoolz/releases/tag/2.5.1)、[SilvDev 的 Left4DHooks](https://github.com/SilvDev/Left4DHooks/tree/f90ae5e62228e0b7baf12cda922e3fd40db844f4)、[HarryPotter 等作者的 MultiSlots / CreateSurvivorBot](https://github.com/fbef0102/L4D1_2-Plugins/tree/b570e9efd9534ea8822f6fc7909704b4ee8fcdf2)；SCAR 连发时序参考 [Weapon Handling API](https://github.com/LuxLuma/Weapon_Handling_API)。本仓库附带全部自研适配源码与对应开源许可。
