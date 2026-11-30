# 发行与声明核对

以本次实际准备提交的游戏包与商店记录为依据。对适用项目记录观察结果、构建或记录位置及相关条款，发现问题时给出具体修改要求。没有相应功能时注明不适用和判断依据。

## 发行和内容身份

- **重复发行记录。** 核对团队及已知合作方发行的近似游戏、软启动和地区版本。列出 Apple ID、Bundle ID、开发者及实际内容关系。同一游戏使用多个 Bundle ID 重复提交时标记为 4.3(a) 待处理，结合实际发行关系给出沿用原 App 或合并变体的方案。正常更新沿用同一 App 记录。 [Apple 4.3](https://developer.apple.com/app-store/review/guidelines/#spam)
- **工程及服务配置归属。** 按实际集成核对 IAP 商品、Game Center、广告、统计、客服、推送和深链配置。记录服务账号或项目的正确归属，清理旧产品或竞品标识及错误链接。由本团队统一管理的 SDK、服务和项目按其实际用途核对，重点验证请求和数据进入正确的应用环境。检查包内可见的公司名、帮助和版权信息是否与本作一致。
- **生效内容与所述功能。** 核对包和远程资源所提供的内容，与描述、截图、预览及付费说明逐项对应。存在地区、账号权限或远程开关差异时记录实际行为及适用条件，确保审核能完整了解已提交的功能和地区差异。发现未说明的隐藏功能或审核期间与上线行为存在误导性差异时，按 2.3 和 2.5.19 处理。 [完整审核资料说明](https://developer.apple.com/help/app-review/before-submitting-for-review/complete-review/) · [Apple 软件要求](https://developer.apple.com/app-store/review/guidelines/#software-requirements)

## 按实际功能启用的检查

| 功能或情况 | 核验内容 | 来源 |
| --- | --- | --- |
| 包含 Unity 及第三方 SDK | 盘点实际打包的 SDK 和版本，按当天 Apple 名单核对隐私清单、必需原因 API 和适用的签名要求。UnityFramework 在 Apple SDK 名单中。检查最终归档中的声明。 | [第三方 SDK 要求](https://developer.apple.com/support/third-party-SDK-requirements/) · [隐私清单](https://developer.apple.com/documentation/bundleresources/privacy-manifest-files) |
| 收集数据或包含广告、分析 SDK | 将真实数据收集和用途与 App Privacy 声明及隐私政策对照。涉及跨公司 App 或网站追踪时核对 ATT 授权及拒绝路径。 | [App Privacy 声明](https://developer.apple.com/app-store/app-privacy-details/) · [数据使用与 ATT](https://developer.apple.com/app-store/user-privacy-and-data-use/) |
| 提供 IAP 或订阅 | 核对商品归属、沙盒产品获取、购买后发放及适用商品的恢复流程。付费协议有效，所选商品与提交版本对应。涉及付费随机物品时按当前 3.1.1 检查购买前概率披露。 | [IAP 审核配置](https://developer.apple.com/help/app-review/before-submitting-for-review/configure-in-app-purchases/) · [Apple 3.1.1](https://developer.apple.com/app-store/review/guidelines/#in-app-purchase) |
| 提供账号创建或第三方登录 | 创建账号的应用需允许用户从 App 内发起删除，验证删除流程。涉及第三方或社交登录时按 4.8 核对等效登录选项和适用例外。 | [账号管理指引](https://developer.apple.com/design/human-interface-guidelines/managing-accounts/) · [Apple 4.8](https://developer.apple.com/app-store/review/guidelines/#login-services) |
| 填写年龄分级、含广告、抽箱或社交内容 | 根据实际功能填写问卷，广告内容与分级相符。包含插屏时检查关闭或跳过操作以及不当广告报告入口。涉及儿童类别时再核对该类别的具体要求。 | [年龄分级](https://developer.apple.com/help/app-store-connect/reference/app-information/age-ratings-values-and-definitions/) · [Apple 广告要求](https://developer.apple.com/app-store/review/guidelines/#software-requirements) |
| 发行设备与网络 | 核对实际可下载设备，覆盖适用的 iPad 兼容模式、布局和操作，以及声明支持的系统。测试首启、资源下载、暂停恢复和断网恢复，解决崩溃与卡死。需联网的功能验证 IPv6-only 网络。 | [设备测试指引](https://developer.apple.com/help/app-review/before-submitting-for-review/test-compatible-devices/) · [Apple 2.1、2.5](https://developer.apple.com/app-store/review/guidelines/#performance) |

记录问题时使用实际对应条款。4.3 结论基于游戏与发行内容，隐私、支付、账号等发现使用各自条款及适用范围。对未知结果标注缺少的证据。
