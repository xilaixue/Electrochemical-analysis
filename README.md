# Electrochemical-analysis
An AI-powered electrochemical analysis skill for OpenCode, supporting EIS, CV, GITT, PITT, and more. Automatically identifies experimental techniques, processes BioLogic EC-Lab files, performs physics-based fitting, and generates scientific visualizations through natural language interaction.
[中文快速上手](#中文快速上手) · [Methods](Methods.md) · [Chat integration](Chat_Integration.md) · [Validation](Verification.md)

## Example conversation

> Fit a synthetic EIS spectrum. Show the circuit parameters and residuals.

> Keep 1–10,000 Hz, switch to uniform weighting and compare with the previous fit.

The bundled example uses a synthetic spectrum with one parallel resistor and constant-phase element in series with R₀. The two fits use different frequency sets and weights, so the change in RMS alone does not establish a better fit.

| Metric | Original | Revised |
|---|---:|---:|
| Included points | 67 | 38 |
| Excluded points | 0 | 29 |
| R₀ (Ω) | 4.20005 | 4.19991 |
| R₁ (Ω) | 32.0005 | 32.0031 |
| Relative RMS (%) | 0.04368 | 0.04297 |

![Synthetic EIS refit with Nyquist, Bode and residual plots](examples/turn2/plot.png)

Inspect the [original result](examples/turn1/result.json) and the [revised result](examples/turn2/result.json). The sample response URLs illustrate the host attachment contract. Running the analysis generates the actual local files.

## What it analyzes

| Technique | Output |
|---|---|
| PEIS / GEIS | Complex nonlinear least squares, circuit candidates, frequency exclusions, residuals and a linear consistency check |
| GITT / PITT | Pulse and step segmentation, regression windows, polarization or decay, conditional apparent diffusivity |
| CV / LSV | Sweep branches, peak potentials and currents, peak separation, optional Tafel windows |
| HPPC / GCPL / CA / CP / OCV | Pulse resistance or step summaries, time, potential, current and integrated charge where applicable |

Technique labels and waveform evidence are reported together. Ambiguous protocols need review. A paired-file mismatch blocks fitting. Diffusion coefficients require a compatible experiment, geometry and numerical checks. Impedance arcs need independent evidence for physical attribution.

## Quick start

**Linux with Python 3.11** — run from the repository root.

~~~bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -I -B .opencode/skills/analyze-biologic/scripts/main.py selftest
.venv/bin/python -I -B check_chat.py
.venv/bin/python -I -B check_api.py
~~~

For direct analysis, leave the original measurement unchanged and supply its full MPT export when available.

~~~bash
.venv/bin/python -I -B .opencode/skills/analyze-biologic/scripts/main.py analyze sample.mpr --reference sample.mpt
~~~

**Offline Windows x64** — prepare the dependencies on a connected computer with Python 3.11+ and pip. The helper uses the hashes in [wheels.json](wheels.json). If you already have the matching wheels, use the local copy option.

~~~bash
python prepare_wheels.py
python prepare_wheels.py --check
~~~

Copy the whole source tree, including the generated wheels directory and the hidden .opencode directory, to the offline machine. Run **install.cmd** with CPython 3.11 x64 installed. Choose the existing OpenCode project, then reload that project. The source tree excludes the third-party wheel binaries.

## 中文快速上手

1. 联网准备机执行 `python prepare_wheels.py`。已有离线依赖包时，改用 `python prepare_wheels.py --from-dir "D:\BioLogicChat\wheels"`。
2. 把项目和生成的 wheels 目录一起复制到 Windows 离线机。双击 `install.cmd`，填入实际运行 OpenCode 的项目目录。详见[安装说明](START.txt)。
3. 在原对话发“跑一组合成 EIS，给我拟合图和参数”，随后说“只保留 1–10000 Hz，改成等权，和上次比较”。实测文件可通过原聊天附件入口提交，配对时使用同次 MPR 和全量 MPT。
4. 有自研前端时，将工具返回的 Markdown、图和下载附件放入同一条助手消息。示例见[聊天接入说明](Chat_Integration.md)和[消息渲染代码](examples/inline.mjs)。

The [skill definition](.opencode/skills/analyze-biologic/SKILL.md) and [stdio MCP server](.opencode/skills/analyze-biologic/scripts/chat.py) work together. A chat host must provide authenticated attachment URLs and separate user workspaces. Optional [archive integration](Archive_Integration.md) is disabled by default. The assistant can stage a draft. Only a separate human approval workflow can submit it.

## Data handling

Use synthetic data for public examples. Keep measurement files, runtime settings, credentials and private reports outside version control. The software processes saved measurements only. It does not control instruments. Review [the validation limits](Verification.md) before applying the results to a new instrument or protocol.
