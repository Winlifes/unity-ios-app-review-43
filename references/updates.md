# 版本更新

当前版本见 `SKILL.md` 的 `metadata.version`。上游固定为 [Winlifes/unity-ios-app-review-43](https://github.com/Winlifes/unity-ios-app-review-43)，只接受 `v主版本.次版本.修订号` 的正式 Release。更新代码通过 HTTPS 下载，核对 GitHub 提供的资产摘要、发布包 SHA-256、逐文件 SHA-256、文件清单和 Skill 版本。摘要用于检查下载与文件完整性，发布账号仍是更新信任来源。

## 使用时自动更新

Skill 启用时和验收脚本入口都会调用 `update_skill.py --auto`。每 24 小时最多尝试联网检查一次，共用检查缓存。发现更高版本后下载到同一文件系统的临时目录，验证通过后替换安装目录，保留原目录备份。验收脚本在导入检查模块前完成更新，并重新启动，报告记录实际执行的版本。

下载或验证失败时保留当前安装。目录替换失败时恢复原目录。更新消息写入验收命令的标准错误流，验收报告的退出码继续表示实际检查结果。此机制在使用时运行，没有安装后台定时任务。

检查记录、更新锁和旧版本备份放在安装目录旁的 `.unity-ios-app-review-43-updates` 文件夹中。备份不会自动删除，确认新版本运行正常后可按需清理。若进程被强制结束而遗留 `lock`，先核对其中 `owner.json` 的 PID 对应的进程已结束，再删除该锁目录。

## 手动检查和更新

```bash
# 只查看最新正式版
python3 ~/.codex/skills/unity-ios-app-review-43/scripts/update_skill.py --check

# 立即检查并安装更高版本，忽略 24 小时缓存
python3 ~/.codex/skills/unity-ios-app-review-43/scripts/update_skill.py
```

通过 `--target` 可指定其他安装目录。Git 源码检出目录自动跳过更新，手动更新也会拒绝替换源码仓库。使用仓库外的独立安装目录。

`.skill-install.json` 保存发行版文件清单。本地文件有新增或改动，或者安装记录缺失时，自动更新停止替换。先检查和保存自己的改动，确定需要采用上游版本后再执行 `--replace-local`，原文件仍保留在备份中。该参数由操作者明确选择，Skill 不应为了完成更新自行添加。

在执行环境设置 `UNITY_IOS_REVIEW_AUTO_UPDATE=0` 可关闭自动更新，手动检查与更新仍可使用。正式版相同或本地版本更高时保持当前安装。包的更新不会自动修改工程配置、已有报告和人工证据，也不会自动刷新 Apple 条款的核对日期。
