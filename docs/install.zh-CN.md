# 安装与启动

推荐 Python 3.12。将候选源码解压到可写目录。普通安装可创建虚拟环境并安装 requirements.txt。复现本次依赖解析时可用 uv 安装带哈希的版本锁。

```sh
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python --require-hashes requirements-lock.txt
uv pip install --python .venv/bin/python --no-deps .
.venv/bin/medaevora-evidence studio serve --host 127.0.0.1 --no-browser
```

Windows 可使用 scripts/quickstart.ps1 或工作区既有双击脚本。Unix 可执行 scripts/quickstart.sh。浏览器检索需要在当前环境运行 Python 的 Playwright Chromium 安装命令。部分统计模型依赖 R，可从工作台「统计环境」核对并配置。合成两两比较的表格流程可离线运行。

隔离本地项目时，将 MEDAEVORA_EVIDENCE_STATE_DIR 与 MEDAEVORA_EVIDENCE_WORKSPACE 设置为独立的私有目录。表格流程无需商业数据库凭据或大模型配置。

Docker Compose 使用时，把 .env.example 复制为 .env 后设置独立访问令牌，再运行 docker compose up --build。默认仅发布到本机回环地址，数据保存在 data。构建前设 MEDAEVORA_EVIDENCE_WITH_R=1 可包含 R 组件。Windows 与 Docker 需在目标环境复验。 如需使用阿里云的 APT 和 PyPI 镜像，在构建前设置 `MEDAEVORA_EVIDENCE_USE_ALIYUN_MIRRORS=1`。

评审发布包时，在独立虚拟环境先为 Python 3.12 安装依赖锁，再安装 Wheel。运行 `python -m pip uninstall medaevora-evidence` 可卸载 Python 包。研究项目和配置保存在独立的数据位置。 [迁移和回滚](../MIGRATION.md)
