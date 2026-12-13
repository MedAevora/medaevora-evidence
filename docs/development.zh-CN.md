# 开发与测试

安装依赖锁后，在源码根目录执行测试。可用独立虚拟环境安装 Wheel，再从仓库之外启动，从而验证打包内容真实可用。

```sh
python -m unittest discover -s tests
python scripts/check_i18n.py
python scripts/smoke_i18n.py
python scripts/smoke_studio_v10.py
python scripts/readiness.py audit
python scripts/readiness.py verify
python scripts/readiness.py sbom
```

浏览器回归需要 Chromium，七路出图验收还需要 R。缺少组件时记录跳过、覆盖范围和实际退出状态。完整历史套件需要原开发工作区的历史用例和夹具。

新增语言时更新 static/locales/index.json，提供同键 JSON 字典。只翻译展示文案，保留表单字段、分析枚举、项目数据和报告 ID。分别验证英文浏览器流程、中文回退及未翻译项。
