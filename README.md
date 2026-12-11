<p align="center">
  <img src="docs/media/webxas-banner.svg" alt="WebXAS — X-ray Absorption Spectroscopy" width="100%">
</p>

<p align="center">
  <strong>X 射线吸收谱分析工作台</strong><br>
  上传光谱，选择分析目的，导出科研图、数值与可复算工程。
</p>

<p align="center">
  <img alt="WebXAS 0.5.2 rc6" src="https://img.shields.io/badge/WebXAS-0.5.2rc6-214C48">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3A6073">
  <img alt="Larch 2026.3.1" src="https://img.shields.io/badge/Larch-2026.3.1-627749">
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#分析工作台">分析工作台</a> ·
  <a href="docs/workflows.md">操作手册</a> ·
  <a href="docs/verification.md">科学验证</a> ·
  <a href="docs/closeout.md">结项记录</a>
</p>

## 分析工作台

<p align="center">
  <img src="docs/media/workbench.webp" alt="WebXAS 首页，展示光谱上传、示例入口和分析模式卡片" width="100%">
</p>

一份谱只需上传一次。切换分析模式时沿用工程中的光谱和分析历史。向导给出边位、处理窗口等建议。列定义、校准标准、适用端元和结构模型由用户确认。需要手动调参时可展开 **高级参数**。

| 分析模式 | 能做什么 |
| --- | --- |
| **光谱处理** | 自动找边、归一化、背景扣除与质量检查。数据覆盖充分时生成 χ(k) 和 R 空间图。 |
| **XANES 分析** | 提取边位和近边特征。给定合适参比或窗口后，可做组分拟合（LCF）与预边积分。多条同边谱可做 PCA/MCR。 |
| **EXAFS 结构拟合** | 用已审查的 FEFF 路径与约束拟合局部结构，查看拟合、残差、路径贡献和参数诊断。 |
| **多谱与联合分析** | 对照样品或工况谱，生成趋势和热图。可用已有联合模型拟合并核查共享参数。 |
| **科研绘图** | 从保存的结果生成单独图件，按图下载 PNG、TIFF、SVG、PDF 及对应数值。 |

**EXAFS 快速初筛**适合比较第一配位壳的候选模型。**专业工作台**提供路径、参数约束和联合模型编辑，以及工程导入导出。

| ZnSe · EXAFS 拟合 | 10 K 铜箔 · 小波图 |
| :---: | :---: |
| <img src="docs/media/znse-fit.webp" alt="ZnSe 实测 χ(k) 与拟合曲线" width="410"> | <img src="docs/media/cu-wavelet.webp" alt="10 K 铜箔实测谱的小波图" width="410"> |
| 实测、模型与拟合区间 | 波数和距离坐标上的信号分布 |

界面图取自结项前在部署工作台执行的实测示例。图件输入、来源和复核口径见[结项记录](docs/closeout.md)。

## 快速开始

使用 **Python 3.12**。从克隆后的仓库根目录执行，首次安装需联网。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m uvicorn xasweb.app:app --host 127.0.0.1 --port 8011
```

<details>
<summary>Windows PowerShell</summary>

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m uvicorn xasweb.app:app --host 127.0.0.1 --port 8011
```

</details>

打开[分析工作台](http://127.0.0.1:8011/auto)。可以上传自己的 XDI、TXT、CSV，也可在「工程与历史」中打开合成示例。项目与任务默认保存在本地 `.runtime/`。

| 入口 | 用途 |
| --- | --- |
| [知识库](http://127.0.0.1:8011/knowledge) / [方法与验证](http://127.0.0.1:8011/methods) | 查处理方法、适用条件和验证案例 |
| [谱库](http://127.0.0.1:8011/database) / [实测示例](http://127.0.0.1:8011/demos) | 加载部署侧的参考谱索引与审查过的示例包 |
| [快速初筛](http://127.0.0.1:8011/quick) / [专业工作台](http://127.0.0.1:8011/pro) | 对照候选近邻、建模、联合拟合与工程复算 |
| [API 文档](http://127.0.0.1:8011/docs) | 查看接口和输入契约 |

GitHub 提供分析源码、公开图件、入门资料和合成工程。实测示例包和完整谱库由部署方按来源许可配置。详见[数据与部署](docs/closeout.md#数据与部署)。

## 科学性与复算

- **方法可查。** 用 Larch 作预处理和 AUTOBK 背景扣除，用 FEFF 路径建模 EXAFS。输出保留窗口、权重和输入来源。R 空间未校正峰位需结合散射模型解释。[算法与实测验证](docs/verification.md)
- **结果可重开。** 工程 ZIP 保存输入、处理状态、模型和已完成的分析。下载单张图时可以同时下载对应数值。[工程和复核流程](docs/workflows.md)
- **结论有适用范围。** 独立实测、参考谱检索和合成回归分别记录。理论谱对比按材料和吸收边报告，已完成的结果支持针对性迭代，600 万结构扩算留在研究阶段。[结项验证与研究记录](docs/closeout.md#验证与研究)

<details>
<summary>开发者 · 构建与测试</summary>

在已激活的 Python 3.12 环境中执行。

```bash
python -m pip install -e ".[test]"
python tools/fetch_test_inputs.py
python -m pytest -q
node --test package/app/tests/browser/*.test.cjs
python -m pip wheel --no-deps --wheel-dir dist .
```

CI 使用 Linux、Windows 运行独立 wheel 安装与科学回归。Times New Roman 模板需要宿主系统提供相应字形。新建 FEFF 路径依赖平台上可调用的 FEFF 引擎，也可直接导入已有路径。

</details>

上游依赖、谱数据和示例路径各自适用原许可。内置专业合成示例的路径及许可见 [ParSeq-XAS 来源](https://github.com/kklmn/ParSeq-XAS/tree/b60f1ac63f20d1ee792223f2ec2e06aadb0cd124)和[随附许可](xasweb/data/PARSEQ-XAS-LICENSE.txt)。
