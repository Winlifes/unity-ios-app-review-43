# App Store 元数据验收

正式验收时查询 Apple 最新字段说明和 2.3、4.1、4.3 条款。下面的百分比为团队试行配置，使用明确的算法计算。Apple 公开指南要求准确的元数据、独特名称及清晰可辨的产品体验，公开条款中没有统一的文案相似度百分比。用户另有明确阈值时采用其值，并在结果中记录。 [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) · [App Store 产品页指引](https://developer.apple.com/app-store/product-page/)

## 收集本作和对照资料

- 先按 [身份与复验记录](review-context.md) 确认用户拟采用的游戏名和实际参考的竞品。工程名、安装显示名、线上名、ASC 待审名及拟采用名分别记录。用户口述名称匹配多款应用时，用链接或 Apple ID 核实；未确认前不擅自选定。拟采用字段尚未保存到 ASC 时单列比较，不能把它写成已保存的送审值。
- 记录本作 Apple ID、版本和 build、美区实际采用的本地化及各字段原文。从拟提交的 App Store Connect 草稿核对。Bundle 名包括 `CFBundleName`、`CFBundleDisplayName` 和相应本地化，Bundle ID 包括构建的 `CFBundleIdentifier` 及 App Store Connect 中的值。
- 优先覆盖用户确认的实际竞品。再在美区查询名称完整匹配、近似拼写和与主要文案相关的在售产品。逐个区分实际竞品、商店近名样本、本作和关联应用，记录链接、Apple ID、Bundle ID、本地化、访问日期和可取得的字段原文。以 Apple ID 及账号记录确认自身更新；名称相同不能证明是本作，Bundle ID 不同不能推断开发者是否相同。近名命中只作为对应字段的查重依据，不充当实际参考竞品或复制内容的证据。结论注明已查询范围。
- 本作 Keywords 字段使用实际提交值。竞品公开介绍与其隐藏 Keywords 字段分别注明来源。ASO 工具推测的词表可用于选词研究，实际重合率使用可核实的字段原文。缺少竞品 Keywords 时标明外部重合率待核验，继续检查本作的准确性、品牌词和长度。
- SKU 是开发者内部字段。查本账号其他 App 及已有内部登记记录的完整 SKU，记录查重结果。外部对照只覆盖实际可取得的数据。同一 App 的正常更新沿用已有 Bundle ID 和 SKU，按 Apple ID 确认本 App 的归属。

## 按字段验收

| 字段 | 检查内容 | 团队试行判定 |
| --- | --- | --- |
| 游戏名与 Bundle 名 | 核对商店名称、安装后显示名和本作品牌的一致性，清理竞品名或旧工程名。商店名 2–30 字符，副标题最多 30 字符。名称还需检查近似拼写、读音及品牌混淆。 | 与已查到的其他 App 名称规范化后完全相同即不通过。相似度超过 80% 时不通过，重新命名后复算。 |
| 副标题 | 内容与本作功能一致，检查是否照搬竞品的整句表达。 | 完全相同或相似度超过 80% 时不通过。 |
| Bundle ID | 用本团队的应用标识，按完整值检查是否残留竞品、模板或其他 App 的身份。核对 Unity iOS 设置、实际构建、签名及商店记录一致。Apple 将 Bundle ID 视为大小写不敏感的唯一标识。 | 与其他 App 完整标识相同、身份错误或与提交记录不一致时不通过。常见反向域名前缀按归属核对。同一 App 更新使用既有标识。 |
| SKU | 按本账号记录查唯一性及归属。Apple 支持字母、数字、连字符、句点和下划线，首位使用字母或数字。保存后 SKU 固定。 | 与本账号其他 App 的 SKU 相同或归属错误时不通过。对未公开的竞品 SKU 记录外部数据不可得。 |
| 介绍 | 对照竞品和其他已查产品的原文，核对所述玩法、功能和付费内容与本作一致，清理竞品名称和遗留文案。最多 4,000 字符。 | 完全相同或连续 5 词片段重复率超过 30% 时不通过。 |
| 宣传文案 | 按实际活动和功能编写，最多 170 字符。 | 完全相同或连续 5 词片段重复率超过 30% 时不通过。短于 5 词的非完全相同文案人工复核并注明判断。 |
| 关键词 | 核对相关性、重复词、无权使用的品牌词和竞品名。通用品类词可以重合。按当前 Connect 限制检查长度。英文内容先核对不超过 100 字符和 100 UTF-8 字节，其他文字按当天字段说明确认。 | 有可核实的对照 Keywords 时，整组词完全相同或集合重合度超过 60% 时不通过。超限时用本作真实功能重新选词。缺对照原文时保留数据缺口。 |
| 商店图标及替代图标 | 对照本作实际图标及竞品品牌，检查主体图形、文字和整体识别性。核对素材来源及本作品牌一致性。 | 发现未授权的品牌或图形、易引发身份混淆的表现时标记需修改，保留对应图像和理由。 |
| 商店截图 | 按设备类型和本地化核对最终提交的整组截图。多数截图展示本作实际运行界面，覆盖画面对应本次版本，宣传文字与实际功能及收费条件一致。 | 展示竞品画面、不存在的玩法、错误 UI 或不满足实际运行画面要求时不通过。 |
| App Preview | 核对实际视频画面、字幕及音轨的来源，预览基于本作录屏，展示对应版本和真实功能。 | 存在未授权内容、竞品实录或虚构功能时不通过。 |
| 支持链接、隐私链接、版权及开发者信息 | 打开链接检查有效性、产品适用范围及联系信息，核对提交方、品牌和权利记录。同一发行商可共用适用于其产品的支持或隐私页面。 | 链接失效、页面属于竞品、联系方式或主体信息错误时不通过。 |

上述字段要求依据 Apple 的说明核对，百分比与查重判定采用团队配置。 [App 信息](https://developer.apple.com/help/app-store-connect/reference/app-information/app-and-compliance-information/) · [版本字段](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/) · [Bundle ID](https://developer.apple.com/documentation/bundleresources/information-property-list/cfbundleidentifier) · [Bundle 显示名](https://developer.apple.com/documentation/bundleresources/information-property-list/cfbundledisplayname) · [关键词指引](https://developer.apple.com/app-store/search/)

图标和品牌按 4.1 核对，截图与预览按 2.3.3、2.3.4 核对。Apple 当前截图指引要求每组按设备评估的截图中超过半数展示 App 实际使用画面。视觉资料通过实际画面和来源判断，记录所观察的相似点及其影响。 [Apple 4.1 指引](https://developer.apple.com/help/app-review/guideline-reference/4-1-prevent-copycat-rejection/) · [截图指引](https://developer.apple.com/help/app-review/guideline-reference/2-3-3-screenshots/) · [预览说明](https://developer.apple.com/app-store/app-previews/)

## 重复度算法

脚本支持美区英文文案。读取 UTF-8 文本，做 Unicode NFKC 规范化和大小写折叠。名称用字母和数字序列比较，忽略空白与标点。介绍按连续字母数字分词，统一空白和标点后比较。其他本地化如需同类百分比，先明确对应的分词与阈值口径。

- 名称、副标题和 Bundle 显示名使用字符级 Levenshtein 编辑距离。相似度为 `100 × (1 − 编辑距离 / 两个规范化字符串长度的较大值)`。
- 介绍和宣传文案使用连续 5 词片段。重复率为 `100 × 本作中也在该对照文案出现的 5 词片段位置数 / 本作 5 词片段总位置数`。逐个对照 App 计算，保留最高分及来源。短文本不足 5 词且非完全相同时标记人工复核。
- Keywords 按逗号拆成词或词组，做空白规范化后去重。集合重合度为 `100 × 交集元素数 / 并集元素数`。排序变化后仍用相同集合比较。通用词和短语保留在计算口径中。
- 全字段规范化完全相同时直接不通过。脚本按未四舍五入的分数判断是否超限，报告显示到小数点后两位。分值在上限内时，继续检查实际语义、品牌使用与功能真实性。
- 逐段复核介绍开头、特色卖点和独特命名。整篇低分时也检查完整照搬的句段，并记录实际命中的内容。发现照搬的特色表达时标记需重写，按本作实装功能重新描述。

## 计算和记录

把同一字段的本作原文与某一竞品原文各存为 UTF-8 文件，调用随 Skill 提供的脚本。`--field` 可选 `name`、`subtitle`、`bundle_name`、`description`、`promotional_text`、`keywords`。`--threshold` 可以覆盖该字段默认百分比。

```bash
python3 scripts/compare_store_metadata.py --field name --current work/our-name.txt --reference work/competitor-name.txt
python3 scripts/compare_store_metadata.py --field description --current work/our-description.txt --reference work/competitor-description.txt --threshold 30
```

脚本路径相对于 Skill 目录。输出 JSON 含算法、重复率、使用的阈值和判定依据。每次验收记录字段、本作原文、对照原文及来源、算法、阈值、最高分、命中的原文片段和结论。SKU 和 Bundle ID 使用对应的身份与唯一性检查。元数据修改后重算受影响字段，再核对最终保存的版本。

当前百分比是尚待团队历史审核结果校准的试行值。保存实际提交版本的元数据快照、采用的阈值和 Apple 审核原文，后续根据有证据的误判或遗漏调整规则。
