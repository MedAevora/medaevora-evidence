# 迁移至 MedAevora Evidence

[English migration guide](../MIGRATION.md)

| 范围 | 新入口 | 兼容方式 |
| --- | --- | --- |
| Python 发行包 | `medaevora-evidence` | 旧发行包是独立分发项。请在新虚拟环境安装，避免同一环境中的文件和命令冲突。 |
| 导入和命令 | `medaevora_evidence` 和 `medaevora-evidence studio serve` | 标准的 `metasearch.*` 导入仍解析到同一模块。旧 `metasearch` 命令、`python -m metasearch` 和历史子命令仍可使用。新代码、资源路径和集成使用新名称。 |
| 配置 | `MEDAEVORA_EVIDENCE_STATE_DIR`、`MEDAEVORA_EVIDENCE_WORKSPACE` | 默认仍读取 `~/.metasearch/studio_config.json`，旧默认工作区仍为 `~/MetaSearchProjects`。可显式指定独立目录。 |
| 运行参数 | 同一新前缀下的 `HOST`、`PORT`、`NO_BROWSER`、`ALLOW_REMOTE`、`ACCESS_TOKEN`、`DOCKER`、`VNC_PORT`、`R_LIB`、`BROWSER_EXECUTABLE` | 原有 `METASEARCH_*` 参数可以使用。原生启动时新参数优先，第三方 API 凭据及内部任务协议的变量名沿用原名。 |
| API | `/studio`、`/api/v10`、Bearer 或 `X-MedAevora-Evidence-Token` | 首页直接进入 V10，模型与数据库设置移至 `/settings`。历史接口、`X-MetaSearch-Token` 和现有签名会话 Cookie 都能继续使用。 |
| 数据 | 现有项目目录和 `.studio-v10/studio.sqlite` | 保留数据结构、方案字段、历史任务、附件和分析修订。 |
| Compose | `evidence` 服务和本地镜像 | 保持 `./data/metasearch`、`./data/projects` 挂载。旧令牌及 R 构建变量兼容。同一端口启动前，请按旧 Compose 配置停止旧服务。 |

运行 `medaevora-evidence studio paths` 可以查看实际配置文件和工作区路径。命令不会创建目录或显示凭据。换版本前停止所有任务和应用进程，在私有位置完整备份配置及项目目录，包括 SQLite 辅助文件和附件。容器部署还需备份两个数据挂载目录。先用副本打开项目并验证，期间两个版本使用独立副本。

回滚时先停止新版，用旧环境启动升级前候选并指向升级前备份。将新版产生的数据另外保存以便核对。无需对数据库执行破坏性降级。旧部署校验工具适用于对应的历史包清单，新候选使用评审 ZIP 校验值和文件清单。
