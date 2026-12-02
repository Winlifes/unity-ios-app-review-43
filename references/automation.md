# 自动化检查

入口为 [audit_release.py](../scripts/audit_release.py)，使用 Python 3.9 及以上版本的标准库。规则依据 Apple 公开字段和本 Skill 的内部标准实现。每次运行输出独立的 JSON 与 Markdown 报告，保留每个语言、字段和文件的发现。

## 执行

把 [配置样例](../assets/release-audit.example.json) 复制到目标工程目录，按已确认的信息填写。配置中的相对文件路径以配置文件目录为基准。没有配置文件时也可先扫描，缺项会在结果中列出。

```bash
python3 ~/.codex/skills/unity-ios-app-review-43/scripts/audit_release.py \
  --project "/path/to/UnityGame" \
  --config "/path/to/UnityGame/release-audit.json" \
  --output "/path/to/review-results"
```

输出目录下每次生成一个独立的 `audit-时间-标识` 文件夹，包含 `audit.json` 和 `audit.md`。同次报告成组发布，重复运行保留此前结果。通过 `--check-urls` 可额外检查公共链接的 HTTP 响应，默认只检查 URL 格式。

| 退出码 | 含义 |
| --- | --- |
| 0 | 已配置范围内检查完成，人工结果已关联本次输入 |
| 1 | 配置、路径读取或执行发生错误 |
| 2 | 存在自动检查或人工记录的不通过项 |
| 3 | 存在需要补资料或人工复核的项目 |

`fail` 为不通过，`review` 为待核验，`pass` 为该项通过，`not_applicable` 为不适用，`not_checked` 为范围提示或没有可取得的对照。报告同时列出各状态。退出码 0 描述本次检查范围，最终审核结论由 Apple 确定。

## 输入

- `app` 填写当前 Apple ID、Bundle ID、版本、build、SKU 和主本地化。全部使用字符串。
- `exported_project` 指 Unity 导出的 Xcode 工程目录。`built_app` 指最终 `.app` 或 `.xcarchive`。多 App 归档需直接选定其中的 `.app`。该版本直接读取目录形态的归档和应用包。
- `metadata` 按本地化填写实际商店字段。也可用 `metadata_dir` 替代，读取 fastlane 风格目录中的 UTF-8 `.txt` 文件，按共享目录、`default`、具体语言目录顺序合并。脚本记录相同字段的冲突文件。支持字段见 [商店元数据验收](store-metadata.md)。
- `sku_inventory` 可填本账号的应用记录，例如 `[{"apple_id": "123456789", "sku": "garden-001"}]`。确认账号没有其他记录时才提供空数组。正常更新使用 Apple ID 排除本 App。
- `features` 按实际功能填写 `true` 或 `false`，未知时保留 `null`。已有接口或 SDK 的源代码命中会提供线索，实际功能及数据行为需复核。
- `reference_markers` 填需要追查的竞品品牌、旧项目或服务标识，命中后定位文件和行号。`additional_inputs` 可填写远程资源目录清单、Addressables 构建报告或相关配置文件，纳入本次快照。

## 竞品资料和 MD5

`competitors` 是现有脚本的对照输入，既可放已确认竞品，也可放商店查重样本；脚本不验证用户参考关系。在独立的 [验收身份记录](review-context.md) 中标明每个 Apple ID 的角色和确认依据，汇总报告分别呈现。不要把搜索命中自动称为实际竞品。每项使用下面的结构，保留可核实的原文。

```json
{
  "app_id": "参考应用的 Apple ID",
  "source_url": "https://apps.apple.com/us/app/...",
  "observed_on": "实际观察日期，采用 YYYY-MM-DD",
  "metadata": {
    "en-US": {
      "name": "实际名称",
      "subtitle": "实际副标题",
      "description": "实际介绍",
      "keywords": null
    }
  }
}
```

相似度复用现有计算脚本的算法与 80%／30%／60% 默认值，`thresholds` 可按字段覆盖。缺少对照字段时记录 `not_checked`，逐项保留数据缺口。中文等其他语言的英文分词适用性需要人工判断。

`asset_scope` 可选 `complete`、`none`、`todo`。`complete` 表示已列出所有适用的直接复用或改制资源，`none` 表示本作没有这一类资源，`todo` 表示尚未盘点。`asset_pairs` 每项填写实际文件。

```json
{
  "kind": "texture",
  "level": "Level 12",
  "current": "Assets/Art/level12.png",
  "reference": "reference-assets/level12-original.png"
}
```

双方按同一处理阶段的文件比较。脚本流式计算 MD5 和 SHA-256，相同 MD5 记为 `fail`，缺文件记为 `review`。实际打包和远程分发映射通过 `asset_delivery` 的人工证据核对。MD5 不同后仍核对素材使用权和实际内容。

## 包配置与隐私检查

检查 Unity 可读的 iOS 身份设置、实际 `Info.plist` 的 Bundle ID、版本和 build，以及声明功能对应的权限说明。最终包身份用于自动判定。存在最终包时，Unity 设置差异和导出中的构建变量作为需要核对构建覆盖逻辑的范围提示。缺少最终包时，导出中的不确定值记为待核验。最终 `.app` 的身份错误、缺少可执行文件、已声明敏感功能缺少用途说明记为不通过。

读取最终包主语言和对应 `.lproj/InfoPlist.strings` 中的显示名。二进制与 XML 格式使用标准库解析，OpenStep 格式使用系统 `plutil`，无法解析时提示人工核对。提供了竞品完整 `bundle_id` 时也检查完整标识冲突。按 Apple ID 排除同一 App 正常更新的自身记录。

读取所提供导出目录和最终应用中的 `PrivacyInfo.xcprivacy`，检查 plist 格式、追踪字段、域名格式、收集数据条目的必要字段及用途值、必需原因 API 条目和非空原因数组。枚举值与原因码是否覆盖真实行为需要结合 Apple 最新要求和实际 SDK 复核。

域名检查兼容供应商清单中的纯域名与 HTTP(S) 域名 URL，拒绝路径、查询、片段和末尾斜线。源码扫描中的二进制 plist 先按 plist 解析，再检查文本线索。必需原因 API 的空顶层数组仍按 Apple TN3181 标记不通过，需根据实际 API 使用情况补充或移除该空字段。

最终包中发现 `UnityFramework.framework` 缺少随包隐私清单时报告不通过。源代码扫描排除 `Library`、`Temp` 等缓存目录，跳过超过 2 MiB 的文本并在报告中注明。源代码提示反映所扫描文件的内容，构建时生成配置、运行时数据流、签名、图像相似性和实际交互由对应人工检查覆盖。

加密声明缺少时提示核对 App Store Connect 问卷。根据实际加密使用情况填写声明。 [Apple 隐私清单说明](https://developer.apple.com/documentation/bundleresources/privacy-manifest-files) · [无效隐私清单排查](https://developer.apple.com/documentation/technotes/tn3181-debugging-invalid-privacy-manifest) · [加密声明](https://developer.apple.com/documentation/bundleresources/information-property-list/itsappusesnonexemptencryption)

## 人工证据与输入指纹

第一次报告给出 `fingerprint`。完成实际验收后，将此值填入 `manual.fingerprint`，用 `checked_on` 记录日期，并为每项填写状态及证据。状态支持 `pass`、`fail`、`todo`、`n/a`，证据可记录录像路径、测试结果或对应资料位置。

基础项目覆盖游戏实际体验、素材权利、商店视觉资料、发行历史、服务归属、运行时隐私、设备测试和年龄分级。内购、订阅、账号、社交登录、追踪和广告根据已声明的功能启用。存在资源对照时，还需核对 `asset_delivery`。不适用时写明依据。

指纹覆盖已读取的源文件、最终包文件、配置、素材对照和商店资料。人工记录本身单独保存，避免填入结果后导致指纹循环变化。输入改变时，先复核受影响项，再关联新指纹和证据。脚本保留 `fail`，缺少日期、证据或有效指纹的通过记录会变为待核验。

对有实际依据的条件性提示，可在 `manual.resolutions` 记录原报告的 `id`、`subject`、`status` 和 `evidence`。状态支持 `pass` 或 `n/a`，同样绑定当前指纹和日期。适用范围包括已在 Connect 完成的加密问卷、合理的 ATS 配置、源代码残留标识复核、本地化名称解析和文字算法的适用性判断。原检查结果仍保留说明及人工证据，缺少输入和明确不通过项继续按原状态处理。

```json
{
  "id": "ios.export_declaration",
  "subject": "从当前报告复制的完整对象路径",
  "status": "pass",
  "evidence": "当前 build 的 App Store Connect 加密问卷核验记录"
}
```

团队允许项在项目决定记录中处理，不填写成 `manual.checks` 的技术通过，也不使用 `manual.resolutions` 覆盖明确不通过项。保留原始自动报告，汇总报告分别给出技术结果与本轮整改状态。修复、改名或身份澄清后同步更新输入、人工记录和报告生成逻辑，不能只改最终 Markdown。具体复验方式见 [验收身份与复验记录](review-context.md)。

规则核对日期与 Skill 版本随报告输出。正式提审仍按 Skill 要求核对 Apple 最新规范，实际审核结果用于后续校准内部阈值。
