# Lightwarden 简体中文版（Lightwarden-zh）

[Lightwarden](https://github.com/hbyunjoe/FFXIV-Lightwarden) 是 FFXIV 的打光、景深与光影插件。本仓库提供它的简体中文构建：自动跟随上游发版，只改界面文本，不改任何功能逻辑，渲染结果与上游一致。

界面文案放在外挂语言文件 `Language.zh-CN.json` 里，插件启动时读取，所以上游更新时不需要重新翻译。

## 订阅地址（卫月 / XIVLauncherCN）

在插件安装器里添加自定义插件仓库：

```
https://raw.githubusercontent.com/shijie101/Lightwarden-zh/main/repo.json
```

安装器里会出现 **Lightwarden-zh**。它与原版内部名相同（`Lightwarden`），安装后会替换原版；想回原版可在安装器里卸载后重新安装原版。

## ⚠️ 先装 ReShade 附加组件

本插件的完整功能依赖上游发布包里的 ReShade add-on（`Lightwarden.addon64` 与着色器）。**那部分版权归原作者所有（All rights reserved），本仓库不包含、也不分发**。请先按上游的说明安装一次上游发布包，把 add-on 装好；之后只装本汉化版即可。

## 更新机制

- 每 6 小时检查一次上游最新发版（也可在 Actions 页面手动 `Run workflow`，勾选 `force` 可强制重建）。
- 上游有新版本时自动：下载对应版本源码 → 打补丁 → 编译 → 发布 release → 更新 `repo.json`。
- 版本号规则：上游 `1.208.2` → 汉化版 `1.208.2.1`，因此在安装器里能正常收到更新提示。

## 汉化范围

覆盖界面里几乎所有可见文本：面板标题、标签、滑杆/复选框说明、按钮、提示、预设名与预设描述、错误提示等。翻译表见 `i18n/Language.zh-CN.json`。

已知不覆盖的部分：

- 由多段字符串拼接出来的动态文本（例如拼了文件名的错误消息），只保留英文骨架。
- 少数代码片段、正则、LUT/着色器名称等本身就非自然语言的字符串。
- 聊天栏输出、日志：保持英文，便于按上游文档搜索。

## 补译与改词

直接编辑 `i18n/Language.zh-CN.json`（`"英文原文": "中文"`），提交后 CI 会自动重新编译发布。

上游更新后新增的界面文案不会自动翻译。每次构建会把缺译文的条目列在根目录 `pending.txt`：

- 要翻的：把 `"英文原文": "中文"` 补进 `i18n/Language.zh-CN.json`，提交即触发重建。
- 不想翻的（品牌名、按键名、代码标识符等）：加进 `i18n/skip.json`，以后不再列出。

批量补译可接入任意 OpenAI 兼容接口的模型，通过环境变量指定端点、密钥与模型：

```powershell
$env:LW_LLM = "https://api.example.com/v1"
$env:LW_LLM_KEY = "sk-..."
$env:LW_MODEL = "model-id"
python i18n\corpus2.py        # 从打好补丁的源码（LW_SRC）提取界面文案
python i18n\translate.py      # 只翻还没有译文的条目，写回 i18n/Language.zh-CN.json
```

## 本地编译（可选）

需要 .NET 10 SDK。

```powershell
git clone https://github.com/hbyunjoe/FFXIV-Lightwarden -b v1.208.2
$env:LW_SRC = ".\FFXIV-Lightwarden\plugin"
python i18n\apply_patch.py
dotnet build "$env:LW_SRC\Lightwarden.csproj" -c Release -p:DalamudLibPath="$PWD\libs\dalamud" -o out
```

`libs/dalamud` 是编译所需的 Dalamud 程序集，只用于编译，不随插件分发。

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `i18n/Tr.cs` | 运行时翻译层（加载 JSON、查表、`##` id 后缀保留、格式化串支持、热重载） |
| `i18n/Language.zh-CN.json` | 翻译表 |
| `i18n/apply_patch.py` | 把 `Tr.cs` 与 `Tr.*` 调用接到上游源码上（幂等） |
| `i18n/wrap.py` `i18n/interp.py` | 给裸露的 ImGui 文本参数、插值字符串加翻译包装 |
| `i18n/corpus2.py` `i18n/translate.py` | 提取界面文案、调用模型补译 |
| `i18n/check_missing.py` `i18n/skip.json` | 构建时报告缺译文的文案、明确不翻译的白名单 |
| `.github/workflows/build.yml` | 自动构建与发布 |
| `repo.json` | 卫月订阅清单（由 CI 生成） |
| `pending.txt` | CI 生成的待翻译清单（由 CI 生成） |

## 许可与致谢

- 插件源码：© hbyunjoe，**GNU AGPL-3.0-or-later**，见 `LICENSE-AGPL-3.0.txt`。本仓库的补丁与构建同样以 AGPL-3.0 发布。
- 每次 release 附带的 `source-zh.zip` 是本次构建所用的完整补丁源码，满足 AGPL 的相应源码要求。
- ReShade add-on 与着色器：© hbyunjoe，All rights reserved，不在本仓库内。
- 汉化文本由机器翻译 + 人工校对，术语参照 FFXIV 国服习惯。
