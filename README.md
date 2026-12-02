# Unity iOS App Review 4.3

[![Checks](https://github.com/Winlifes/unity-ios-app-review-43/actions/workflows/checks.yml/badge.svg)](https://github.com/Winlifes/unity-ios-app-review-43/actions/workflows/checks.yml)

用于 Unity iOS 游戏和美区 App Store 资料的 Codex Skill。自动扫描工程、Xcode 导出、最终 `.app` 或 `.xcarchive`、商店字段、竞品文案及指定资源对照，生成逐项 JSON 与 Markdown 验收报告。

**当前版本 1.2.3 · Python 3.9+ · MIT**

## 安装

克隆源码后，用更新器把最新正式 Release 安装到 Codex 的 Skill 目录。

```bash
git clone https://github.com/Winlifes/unity-ios-app-review-43.git
python3 unity-ios-app-review-43/scripts/update_skill.py \
  --target "${CODEX_HOME:-$HOME/.codex}/skills/unity-ios-app-review-43"
```

也可从 [Releases](https://github.com/Winlifes/unity-ios-app-review-43/releases/latest) 下载版本 ZIP，解压其中的 `unity-ios-app-review-43` 文件夹到 Skill 目录，保留附带的 `.skill-install.json`。已有同名安装时，先保留原目录并核对本地修改。

安装后在 Codex 中调用 `$unity-ios-app-review-43`，并提供目标 Unity 工程。配置样例见 [assets/release-audit.example.json](assets/release-audit.example.json)，完整流程见 [SKILL.md](SKILL.md)。

## 命令行验收

把配置样例复制到目标工程，填入实际数据后运行。

```bash
python3 ~/.codex/skills/unity-ios-app-review-43/scripts/audit_release.py \
  --project "/path/to/UnityGame" \
  --config "/path/to/UnityGame/release-audit.json" \
  --output "/path/to/review-results"
```

每次创建独立的报告目录，包含 `audit.json` 和 `audit.md`。退出码 `0` 表示配置范围内检查完成，`1` 表示输入或执行错误，`2` 表示存在不通过项，`3` 表示需要资料或人工复核。[自动化说明](references/automation.md) 列出字段、覆盖范围和人工证据格式。

检查包含包身份、隐私清单结构、权限用途说明、商店字段限制、SKU 记录冲突、竞品文字比较和资源 MD5 对照。源码扫描提供 SDK 与残留标识线索。实际玩法、视觉呈现、素材权利、运行时隐私及设备表现仍需实测，人工结果绑定本次输入指纹。

验收前按 [身份与复验记录](references/review-context.md) 分别确认工程名、拟采用名、ASC 待审名和线上名，以及用户指定竞品。商店近名样本另行标记。团队允许项、修复复验和撤回的旧结论保存在项目记录中，并随报告重新生成。

运行验收前会按 [Unity 运行环境恢复](references/unity-runtime-recovery.md) 检查目标 Editor 与 MCP，打开未启动的工程，并在已授权范围内补齐兼容的 MCP 依赖、恢复连接和核对项目身份。恢复后继续实际运行验证。

## 自动更新

默认在使用时检查本仓库的正式 Release，24 小时内共用结果。发现更高版本后验证下载摘要和逐文件哈希，完成替换并保留旧版本备份。离线、下载异常和校验失败时继续使用当前安装。本地改动会阻止自动替换。源码 Git 检出目录自动跳过更新。

```bash
# 立即查询，保持当前安装
python3 ~/.codex/skills/unity-ios-app-review-43/scripts/update_skill.py --check

# 立即检查并更新
python3 ~/.codex/skills/unity-ios-app-review-43/scripts/update_skill.py

# 本次验收关闭自动更新
UNITY_IOS_REVIEW_AUTO_UPDATE=0 python3 \
  ~/.codex/skills/unity-ios-app-review-43/scripts/audit_release.py \
  --project "/path/to/UnityGame" --output "/path/to/review-results"
```

备份和缓存位置、手动处理本地修改的方法见 [更新说明](references/updates.md)。更新仅向 GitHub 请求版本和发行包，工程、配置和报告保留在本地。显式启用 `--check-urls` 时，还会访问配置中的公共支持与隐私链接。

## 标准与边界

名称和副标题相似度默认上限 80%，介绍及宣传文案重复率默认上限 30%，可核实关键词的集合重合度默认上限 60%。这些是可配置的内部试行标准，尚未基于实际审核结果校准。资源 MD5 不同也是内部检查项。它们均不能代表 Apple 的判定标准或素材使用许可，也不能保证通过审核。

按 [Apple 4.3](https://developer.apple.com/app-store/review/guidelines/#spam)、[4.1](https://developer.apple.com/help/app-review/guideline-reference/4-1-prevent-copycat-rejection) 和 [5.2](https://developer.apple.com/app-store/review/guidelines/#intellectual-property) 核对实际产品及第三方内容。发布包只包含 Skill、说明、模板和脚本。测试使用合成数据，仓库不包含游戏工程或竞品素材。

## 开发与发布

```bash
python3 -B -m unittest discover -s tests -v
python3 -B tools/build_release.py
```

测试覆盖验收结果、证据指纹、更新校验、本地改动保护和安装失败恢复。CI 在 macOS 与 Linux 执行。macOS 使用原生 `plutil` 解析 OpenStep 格式的本地化名称，其他环境无法解析时会提示人工核对。

发布时先修改 `SKILL.md` 中的版本及本说明，合并通过检查的代码，再推送对应的 `vX.Y.Z` 标签。[发布工作流](.github/workflows/release.yml) 会重跑测试、校对标签版本、构建 ZIP 与 `release-manifest.json`，上传后发布正式 Release。自动更新器只从已发布的正式版安装。

代码与文档使用 [MIT License](LICENSE)。
