# 版权与合规说明

本仓库是一个**下游汉化分支**，不是原项目的官方发行版。

## 1. 上游

- 项目：Lightwarden — FFXIV 打光/景深/光影插件
- 作者：hbyunjoe
- 仓库：https://github.com/hbyunjoe/FFXIV-Lightwarden
- 许可：**GNU Affero General Public License v3.0 or later**（见 `LICENSE-AGPL-3.0.txt`）

AGPL-3.0 明确允许任何人复制、修改、再分发本项目，条件是要保留版权声明与许可、标明修改、并以同一许可提供源码。本仓库据此进行汉化构建。

## 2. 本仓库做了什么修改

只做界面文本本地化，不触碰功能逻辑：

1. 新增 `i18n/Tr.cs`（运行时翻译层），由 `apply_patch.py` 复制进上游源码树；
2. `Ui.cs` 的界面封装方法、`Plugin.cs` 的构造与帧循环里插入 `Tr.T(...)` / `Tr.Init()` / `Tr.Tick()`；
3. `wrap.py` / `interp.py` 给裸 ImGui 调用与插值字符串加上翻译包装；
4. 运行时从 `Language.zh-CN.json` 读取译文。

任何时刻的完整修改后源码都能在对应 release 的 `source-zh.zip` 里取得，也可以对照 `i18n/apply_patch.py` 在上游源码上重放。

## 3. 不包含的内容

上游发布包里的 **ReShade 附加组件（`Lightwarden.addon64`、着色器与预设资源）版权归作者所有，保留一切权利（All rights reserved）**，其许可与 AGPL 的插件代码不同。本仓库**不打包、不分发**这些文件；用户需自行从上游发布包安装一次 add-on。

## 4. 商标与署名

- 插件名与作者署名在 `repo.json` 中同时标注原作者与汉化者；
- 不暗示原作者对本汉化版的认可或背书；
- 若原作者提出异议，本仓库会按要求改名或下线。

## 5. 免责

汉化版按原样提供，不提供任何担保。游戏插件使用风险自负，请遵守游戏服务条款。
