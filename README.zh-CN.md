# MedAevora Evidence

MedAevora 旗下的医学循证系统。将文献获取、研究复核、数据提取、统计分析和出图连接在本地工作台。

在本机完成证据获取、结构化审查、Meta 分析和结果导出。当前项目支持从研究问题、题录或 PDF、Excel 或 CSV 三种起点进入。分析路线包括两两比较、网状比较、诊断准确性、患病率与单组、病因、安全性和预后。

[MedAevora 项目命名](docs/medaevora-brand.md) · [English](README.md) · [中文安装指南](docs/install.zh-CN.md) · [中文使用指南](docs/usage.zh-CN.md) · [中文开发指南](docs/development.zh-CN.md) · [API](docs/api.zh-CN.md)

macOS 和 Windows 可沿用原有双击启动入口。终端可执行以下命令。建议使用 Python 3.12。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m medaevora_evidence studio serve --host 127.0.0.1 --no-browser
```

打开工作台后创建两两比较分析，选择「已有 Excel / CSV」，导入示例表，保存并校验，运行主分析后复核并导出。示例流程无需外部模型和商业数据库凭据。部分统计模型需安装 R。 [本地工作台](http://127.0.0.1:8765/studio) · [合成两两比较示例](examples/v10/A_synthetic.csv)

V10 与 V9 设置页共享浏览器语言偏好，可手动切换中英文。部分动态状态、旧界面及外部服务消息仍使用原语言。请在发表前核对纳排、原始数据、统计设定和图表。 [架构说明](ARCHITECTURE.md) · [验收与发布准备报告](docs/global-validation.md)

本地候选版本供项目所有者审阅，现行非商业条款继续有效。公开仓库、发布和开源许可证选择须经所有者批准。 [现行条款](LICENSE) · [贡献指南](CONTRIBUTING.md) · [引用元数据](CITATION.cff)
