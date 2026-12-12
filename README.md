# Wilds Beta Transfer

将 Steam 正式版《怪物猎人：荒野》的猎人装备、装饰品和道具箱内容合并到同一 Steam 账号下的 Ascendance Beta 角色。适用于 Windows x64。

**[下载 v0.2 便携版](https://github.com/OranImp/Wilds-Beta-Transfer/releases/download/v0.2/Wilds-Beta-Transfer-0.2-Win64.zip)** · [版本说明与校验值](https://github.com/OranImp/Wilds-Beta-Transfer/releases/tag/v0.2)

> 实验性工具。已在本地存档副本上测试合并、重复运行和回退。尚未确认游戏内穿戴与联机兼容性。请自行保留独立备份，遵守游戏和测试规则。

## 快速使用

1. 两个版本都要先创建角色，保存后退出，等待 Steam 云同步完成。
2. 下载上方 Win64 压缩包，完整解压到可写目录，双击 **Start.cmd**。GitHub 自动生成的 Source code 包不含 Python 运行环境。
3. 启动时直接回车默认直连，也可输入代理地址。选择只在本次运行有效。
4. 选 **1**，选 Steam 用户。第一次使用按提示输入 **Y** 下载存档解析组件，或按[使用说明](使用说明.txt)手动放入文件。组件通过 SHA-256 校验后可离线使用。
5. 分别选择正式版来源角色和 Beta 目标角色。预览数量后，输入 **APPLY** 写入，直接回车取消。

## 合并范围

- 装备只写入空位。武器、防具、护石和猎虫按属性及镶嵌组合去重，无法匹配的编号会跳过。
- 道具箱和装饰品按两边较高的数量合并。保留 Beta 当前穿戴、随身袋、角色身份、外观与任务进度。
- 正式版存档只读。仅替换选中的 Beta 角色文件，工具不修改游戏主包，也不会上传存档。

## 备份和恢复

写入前会备份并核对两个版本的存档。备份保存在本机的 `%LOCALAPPDATA%\WildsBetaTransfer\Backups`，按 Steam 用户和时间区分。

如需撤销，请退出游戏，重新启动工具，选 **2**，核对备份时间和目标文件后输入 **RESTORE**。这会恢复该角色在备份时的全部状态，包括此后的进度变化。回退前也会备份当前文件。请勿公开分享备份文件。

## 从源码运行

在 Windows x64 的 Python 3.14 环境中运行 `python -X utf8 transfer.py`。请保留同目录下的 `ids.json`。如需使用 Start.cmd，将 [Python 3.14.7 嵌入版](https://www.python.org/ftp/python/3.14.7/python-3.14.7-embed-amd64.zip) 解压到 runtime 子目录。

兼容表为本次 Beta 的静态编号快照，适配 Steam AppID 2246340 和 3065170 的已测试角色结构。其他版本可能不兼容。编号匹配也不能保证游戏开放了相应功能。

## 致谢

- [Suoline/wilds_hr](https://github.com/Suoline/wilds_hr/tree/40b730f9cffcd082fe7a9d5d5d4dfd01c7800eed) 提供单独获取的存档解析组件。
- [kvasszn/ree-save-editor](https://github.com/kvasszn/ree-save-editor) 提供存档结构和枚举参考。
- 便携版附带 Python 运行环境，许可见包内 runtime/LICENSE.txt。
