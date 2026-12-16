# Wilds Beta Transfer

将 Steam 正式版《怪物猎人：荒野》的猎人装备、装饰品和道具箱内容合并到同一 Steam 账号下的 Ascendance Beta 角色。适用于 Windows x64。

**[下载 v0.6.5 便携版](https://github.com/OranImp/Wilds-Beta-Transfer/releases/download/v0.6.5/Wilds-Beta-Transfer-0.6.5-Win64.zip)** · [版本说明与校验值](https://github.com/OranImp/Wilds-Beta-Transfer/releases/tag/v0.6.5)

**v0.6.5 离线套件（GSE 模拟层）兼容**：自动识别并优先使用 `%APPDATA%\GSE Saves\3065170\remote\win64_save\` 下的 Beta 存档，正式版存档自动回落到 Steam `userdata` 的 `2246340` 目录；汇总 GSE 配置与本机 Steam 账号作为候选，按存档校验结果分别为正式版与 Beta 反推身份，兼容两端由不同账号加密的离线套件；手动定位支持拖入 `GSE Saves` 目录。

**[下载 v0.6.3 便携版](https://github.com/OranImp/Wilds-Beta-Transfer/releases/download/v0.6.3/Wilds-Beta-Transfer-0.6.3-Win64.zip)** · [版本说明与校验值](https://github.com/OranImp/Wilds-Beta-Transfer/releases/tag/v0.6.3)

**[下载 v0.6.4-beta.1 测试版 / Pre-release](https://github.com/OranImp/Wilds-Beta-Transfer/releases/download/v0.6.4-beta.1/Wilds-Beta-Transfer-0.6.4-beta.1-Win64.zip)** · [测试版说明](https://github.com/OranImp/Wilds-Beta-Transfer/releases/tag/v0.6.4-beta.1)：放开 Beta 客户端已有 `ch03` 模型的 13 套纯外观 / 付费 DLC 防具白名单（35 个部件，含宇宙机装、毛茸茸兽耳/兽尾、公会骑士等），**尚未实机验证**（受 Steam AppID 鉴权限制可能仍需搭配相关 Mod 或以游戏实际表现为准）。

**v0.6.3 搬家目录兼容与手动定位**：兼容 Steam / `userdata` / `LocalAppData` 目录为 NTFS 联接点或符号链接（如 C 盘搬家工具迁移后）的场景，自动切换至实际目录；若存档内部仍存在链接或联接，报错直接打印具体命中路径与目标位置；当默认 Steam 目录找不到存档或读取失败时，支持手动输入或拖入 Steam 目录、`userdata` 目录、账号目录或 Beta 存档目录/文件。

**v0.6.2 原位清理与启动提示**：自动原位清理 Beta 原存档中遗留的错位/不兼容外观解锁位与无效饰物绑定（可直接原位修复 `v0.6` 或旧脚本残留），修复残缺外观组合的 `_EquipVisible` 对称性，并在 `Start.cmd` 加入缺少运行环境时的中文提醒。

**v0.6.1 幻化兼容性修复**：过滤不兼容的武器外观，清除残缺整套外观及对应染色标记，跳过过滤后只剩空位的外观组合，保留 Beta 饰物。游戏内黑屏问题尚未实机验证。

> 实验性工具。已在本地存档副本上测试合并、重复运行和回退，并已实机验证猎人当前外观穿戴与猎人装备个人组合，机械武器零件、其他组合与联机兼容性仍需验证。请自行保留独立备份，遵守游戏和测试规则。

## v0.6 全量迁移、外观解锁、个人组合与破碎大剑修复

- **个人组合迁移（追加至空位，不覆盖 Beta 原有组合）**：同步装备个人组合（`_EquipMySet`）、外观个人组合（`_AppearanceMySet`）、道具个人组合（`_ItemMySet`）与自定义快捷轮盘组合（`_CustomShortcutMySet`）。变长组合名称自动重算 RSZ 4/8/16 字节对齐，全程保留 Beta 原有 `*_ver`、`ItemOrder_*`、随从装备与增幅装备槽。
- **外观解锁与装备/货币扩展**：
  - 猎人防具外观解锁（`_OuterArmorFlags`）按正式版 `1205` → Beta `2485` 的 B 型/女性步长自动重映射，并经 Beta 有效防具白名单过滤，避免点到未定义条目崩溃；
  - 同步解锁 14 种武器外观（`_OuterWeaponFlagParam`）；
  - 新增机械武器零件（`_ArtianPartsBox` / `_ArtianCreateCount`）与资金/公会点数（`_BasicData`，取较高值）迁移；故意保留 Beta 原有随从装备与外观（因 Beta 客户端仅保留少量随从护甲模型，避免模型缺失导致艾露猫身体消失）。
- **新增 `ALL` 模式**：在穿戴提示处输入 `ALL`，在 `WEAR`（主副武器、五件防具、护石）基础上进一步同步猎人当前外观穿戴、染色/可见性、随身道具与快捷轮盘（仍保留 Beta 增幅装备、随从装备/外观、角色身份、任务进度与 `ItemOrder_*`）。
- **破碎大剑修复与操虫棍 `WEAR` 正式内置**：
  - 兼容表 `ids.json` 补回被旧提取脚本误过滤的“碎裂封镜之剑 / 碎裂封镜之剑【龙窝】”（`[13, 0, 89]`、`[13, 0, 90]`）；
  - 正式合并 [PR #2（krocci）](https://github.com/OranImp/Wilds-Beta-Transfer/pull/2)，`WEAR` / `ALL` 模式原生支持主副武器操虫棍穿戴，并优先匹配原猎虫或保留 Beta 原有有效绑定。

## v0.5.1 操虫棍猎虫索引与装备箱崩溃修复

- **操虫棍猎虫引用重映射与原位修复**：迁移操虫棍时自动将绑定的猎虫索引（`FreeVal3`）重映射到 Beta 装备箱中的有效猎虫槽位；若之前用旧版合并导致操虫棍引用了错误槽位，重新合并一次即可自动原位修复（提示“已自动修复 N 把现有 Beta 操虫棍的异常猎虫索引”）。
- **防止 `EquipmentGemIndex` 模板污染**：优先挑选未镶嵌装饰品的同类型装备模板，无干净模板时回退到 Beta 默认值，避免误复制已镶嵌装饰品。
- **内置自动备份提示**：每次输入 `APPLY` 写入前都会自动保存“合并前”备份到 `%LOCALAPPDATA%\WildsBetaTransfer\Backups`，无需提前手动选 `3`；若出现异常，直接选 `2` 回档，并在 Steam 弹出云存档冲突时选择**上传本地存档**。

## v0.5 内置存档编解码（完全离线）

- **内置存档编解码模块**（[save_codec.py](save_codec.py)）：不再依赖外部组件或首次联网下载，解压后双击 `Start.cmd` 即可直接离线运行。
- **启动不再询问代理**：移除联网下载和代理设置步骤。
- **内置 OpenSSL 加速**：优先调用随附运行库自带的 `libcrypto-3.dll` 执行 AES-128-OFB 加解密，显著加快存档读取速度。
- **开源协议切换为 GNU GPL-3.0**：详见 [LICENSE](LICENSE)。

## v0.4.3 可选同步当前穿戴

选择菜单 **1** 或 **4**，选好两个角色后，在穿戴提示处选择操作。

| 输入 | Beta 角色的穿戴变化 |
|---|---|
| 直接回车 | 保留当前穿戴 |
| `WEAR` | 同步正式版当前的主副武器、五件防具和护石。**来源空位会卸下对应装备** |
| `ALL` | 在 `WEAR` 基础上进一步同步猎人当前外观/染色/可见性、随身道具与快捷轮盘，保留 Beta 饰物 |

三种方式都会合并库存、个人组合、猎人外观解锁位、机械零件、资金与公会点数并补齐强化标记，保留 Beta 增幅装备、随从装备/外观和原有配装预设。核对预览后输入 `APPLY` 才会写入。

感谢 [krocci 的贡献（PR #1 / PR #2）](https://github.com/OranImp/Wilds-Beta-Transfer/pull/2)。

## v0.4.2 装备强化修复

合并时会为所选 Beta 角色补齐装备强化所需的任务完成标记 002170 和 010115。预览会列出缺失的标记。已用旧版转移的角色可再次选择 1 或 4，选回原来的来源和目标，在穿戴提示处直接回车，核对预览后输入 APPLY。即使没有新增装备也能补齐标记，无需先回档。再次合并仍会按原规则同步装备和物品，请留意预览中的数量变化。

## 菜单（全部离线运行）

| 选项 | 用途 |
|---|---|
| 1 自动查找并预览合并 | 把正式版的装备和物品加入 Beta 角色 |
| 2 回档 | 按账号、备份时间和版本选择单个文件或该版本的全部备份文件 |
| 3 立即备份 | 备份选中账号下找到的正式版和 Beta 存档，只安装一个版本也可使用 |
| 4 导入本地或云存档文件 | 从外部文件读取正式版角色 |

## v0.4.1 免安装正式版导入

读取角色期间请等待列表出现，无需重复按回车。选择正式版和 Beta 角色时，空回车会被忽略，输入 Q 退出。写入确认时直接回车仍会取消。

无需安装正式版。请准备同一 Steam 账号的正式版角色文件，并在本机保存 Beta 角色。

1. 选 4，选择 Beta 所属的 Steam 账号，拖入 data001Slot.bin 或所在文件夹并按回车。支持工具备份中的 Retail 文件夹和中文路径。
2. 只有云存档时，在路径提示处输入 C 打开 Steam 官方网页，登录同一账号，下载 win64_save/data001Slot.bin，再拖入工具。网页地址 https://store.steampowered.com/account/remotestorageapp/?appid=2246340
3. 工具不接收 Steam 密码或验证码。浏览器自行处理下载，工具本身不上传任何账号或存档数据。云端没有角色文件时，请使用自己的本地备份。
4. 选 1 时优先读取 Steam 默认存档目录，找不到正式版文件会自动转到手动导入。外部文件只读，不放入 Steam 目录或回档列表，请自行保留。

联机提示：有玩家反馈移植后出现“未到开放时间”，完全退出并重启游戏后可以进入。原因尚未确认。若仍无法进入或加入任务后掉线，建议先备份当前进度，再用选项 2 恢复合并前的 Beta 角色存档。

## 快速使用

1. 准备正式版存档并在本机保存 Beta 角色，退出游戏，等待 Steam 云同步完成。
2. 下载 `Wilds-Beta-Transfer-0.6.5-Win64.zip` 便携版压缩包，**请勿在压缩包内直接双击运行，请先完整解压到普通可写文件夹后再双击 `Start.cmd`**；**请勿下载 GitHub 自动生成的 `Source code` 源码包**（不含 Python 运行环境），请下载 Release 页面的 Win64 便携版压缩包。
3. 选择操作模式：**3** 立即备份，**2** 回档，**1** 自动查找并预览合并，**4** 导入本地或云存档文件（无需安装正式版）。工具已内置存档编解码，无需联网下载组件，也无需设置代理。
4. 合并时选本机 Steam 用户，分别选择正式版来源角色和 Beta 目标角色。回车保留 Beta 当前穿戴，输入 **WEAR** 同步当前装备穿戴，输入 **ALL** 额外同步猎人当前外观、随身道具与快捷轮盘。三种方式都会合并库存、个人组合、猎人外观解锁位、机械零件、资金/公会点数并补齐强化标记。预览后输入 **APPLY** 写入，直接回车取消。

## 合并范围

- 装备只写入空位。武器、防具、护石和猎虫按属性及镶嵌组合去重，无法匹配的编号会跳过。
- 机械武器零件（`_ArtianPartsBox` / `_ArtianCreateCount`）、资金、公会点数、道具箱和装饰品均合并或取两边较高值；正式版道具箱或装饰品箱出现重复编号时只取最高数量不累加，Beta 目标箱出现重复编号仍停止写入。
- 外观解锁与个人组合：猎人防具与武器外观解锁按白名单安全开启（含正式版 B 型防具步长重映射）；装备/外观/道具/快捷轮盘个人组合仅追加到 Beta 空位，不覆盖 Beta 已有组合，并保留 Beta 原有 `*_ver` 与 `ItemOrder_*`；刻意保留 Beta 原有随从装备与随从外观（因 Beta 客户端删减了大部分正式版艾露猫护甲模型，防止穿戴后艾露猫模型消失）。
- **WEAR / ALL** 同步主副武器、五件防具和护石；**ALL** 额外同步猎人当前外观穿戴、染色/可见性、随身道具与快捷轮盘。来源空位会卸下对应装备，始终保留 Beta 饰物、增幅装备、随从装备/外观、角色身份、任务进度（002170 / 010115 强化标记除外）与既有 `ItemOrder_*`。
- **操虫棍**：主副武器都优先匹配原猎虫。匹配不到时，已有操虫棍保留有效绑定，新入箱的操虫棍可使用默认猎虫。预览会提示需要进游戏更换猎虫的部位。没有可用猎虫时仅合并库存，保留当前穿戴。若 Beta 已有异常引用且没有猎虫可供修复，仍会停止写入。
- 其他穿戴项无法完整匹配时，请重新运行并直接回车保留 Beta 穿戴。
- 正式版存档只读。仅替换选中的 Beta 角色文件，工具不修改游戏主包，也不会上传存档。

## 备份和回档

选择 **3** 可独立备份。**每次在合并预览输入 `APPLY` 写入或回档前，工具都会自动保存“合并前”/“回档前”备份**，无需提前手动选 **3**。备份保存在 `%LOCALAPPDATA%\WildsBetaTransfer\Backups`，按本机 Steam 用户和时间区分。如回档后 Steam 提示云存档冲突，请选择**上传本地存档**以防止云端旧档覆盖。请勿公开分享备份。

选择 **2** → 选择用户和时间 → 选择一个版本的全部备份文件或单个文件 → 核对“覆盖、补回、相同”提示 → 输入 **RESTORE**。支持 v0.2 工具生成的备份。备份中没有的文件不会被删除。若当前已无存档，工具只能补回文件，无法备份不存在的内容。

**正式版角色集合文件可能包含多个角色，回档会一并撤销这些角色后续的进度。** 想撤销一次合并，通常只需选合并前的那份 Beta 角色文件。如需撤销一次回档，请选对应的“回档前”备份。正式版只有明确选择其回档时才会写入。

程序按文件替换，写入失败会尝试还原已替换的文件。多文件回档期间不要启动游戏、关闭窗口或断电。出现异常请先保留备份并核对 Steam 云同步状态。

## 离线套件（GSE 模拟层）兼容

本项目可直接用于 **MHWilds Offline Kit** 一类使用 Steam 模拟层（Goldberg / GSE）的离线环境，无需手动改路径。

### 存档位置自动识别

工具会按以下顺序查找存档，**GSE 模拟层优先于 Steam userdata**：

| 版本 | 默认位置 |
|---|---|
| Beta（3065170） | `%APPDATA%\GSE Saves\3065170\remote\win64_save\` |
| 正式版（2246340） | `D:\...\Steam\userdata\<SteamID32>\2246340\remote\win64_save\` |

正式版存档始终由真 Steam 托管，因此 GSE 布局下会自动回落到本机 Steam `userdata` 中对应账号的 `2246340` 目录；若 `%APPDATA%\GSE Saves\2246340` 存在则直接使用。手动导入（选项 **4**）仍可用于没有正式版安装的情况。

> ⚠️ **同时存在两套 Beta 存档时，请确认工具选中的是 GSE 那一套。**
> Steam `userdata\<id>\3065170\` 与 `%APPDATA%\GSE Saves\3065170\` 可能有同名 `SS4_*.bin`
> 但内容不同（实测 SHA256 全不一致）。离线套件运行时读写的是 GSE 那套，
> 对另一套合并不会生效。工具已默认优先 GSE，并在启动时打印所选目录。

### 双身份自动反推

GSE 模拟层的账号身份（`GSE Saves\settings\configs.user.ini` 里的 `account_steamid`）与
真 Steam 账号可能不同，**两套存档会用不同密钥加密**。工具不会信任任何配置文件，而是：

1. 汇总所有候选身份——GSE 配置里的 `account_steamid`、本机所有 Steam `userdata` 账号（SteamID32 + `76561197960265728`）；
2. 对正式版与 Beta 存档**分别**逐个候选试解，以 CityHash64 校验通过为唯一判据；
3. 若两者身份不同，打印提示并分别处理。

因此即使 GSE 与 Steam 账号不一致，也能正确解密、合并并重新加密。

### 环境要求

`Start.cmd` 使用包内 `runtime\python.exe`。本项目在 **Python 3.14.7** 下测试全绿；
Python 3.12 / 3.13 亦可运行。3.10 / 3.11 会因 `Path.is_junction()` 与
`TestCase.enterContext()` 缺失导致部分单元测试失败（主程序本身不受影响）。

运行全部测试（含 GSE 适配测试）：

```
runtime\python.exe -X utf8 -m unittest discover -s . -p "test_*.py"
```

当前共 **100 项**：上游 75 项 + `test_gse_layout.py` 25 项。

## 从源码运行

在 Windows x64 的 Python 3.14 环境中运行 `python -X utf8 transfer.py`。请保留同目录下的 `save_codec.py`、`appearance_map.py` 与 `ids.json`。如需使用 Start.cmd，将 [Python 3.14.7 嵌入版](https://www.python.org/ftp/python/3.14.7/python-3.14.7-embed-amd64.zip) 解压到 `runtime` 子目录（便携版已内置，普通用户无需单独下载）。

运行 `python -m unittest -v` 可执行离线单元测试。

兼容表为本次 Beta 的静态编号快照，适配 Steam AppID 2246340 和 3065170 的已测试角色结构。其他版本可能不兼容。编号匹配也不能保证游戏开放了相应功能。

## 许可与致谢

- 本项目采用 **GNU GPL-3.0** 协议开源，完整条款见 [LICENSE](LICENSE)。
- [kvasszn/ree-save-editor](https://github.com/kvasszn/ree-save-editor)（GNU GPL-3.0）提供 RE Engine DSSS / Mandarin 存档格式、加密算法与结构枚举参考。
- 感谢 [krocci](https://github.com/krocci)（[PR #1](https://github.com/OranImp/Wilds-Beta-Transfer/pull/1)、[PR #2](https://github.com/OranImp/Wilds-Beta-Transfer/pull/2)）贡献 `WEAR` 当前穿戴与主副操虫棍同步支持及完整单测。
- 感谢 [juice094](https://github.com/juice094)（[PR #3](https://github.com/OranImp/Wilds-Beta-Transfer/pull/3)、[PR #4](https://github.com/OranImp/Wilds-Beta-Transfer/pull/4)、[PR #5](https://github.com/OranImp/Wilds-Beta-Transfer/pull/5)）贡献外观位索引换算模块（`appearance_map.py`）与单元测试，并提供 Beta 外观实机验证及 `*_ver` / `ItemOrder_*` 字段结构测绘与避坑记录。
- 便携版附带 Python 运行环境，许可见包内 `runtime/LICENSE.txt`。
