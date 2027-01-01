# Electrochemical-analysis
Analyze electrochemical measurements from multiple instruments inside Codex or OpenCode. Ask which model the measurements support, inspect the fit and its limitations, then revise a window or plan a follow-up experiment in the same chat.

[Windows x64 offline package](https://github.com/xilaixue/Electrochemical-analysis/releases) · [Worked examples](examples/README.md) · [中文快速上手](#中文快速上手) · [Methods](Methods.md) · [Chat integration](Chat_Integration.md) · [Validation](Verification.md)

## v1.6.0 · One conversation for instruments, batches and review

Open the existing conversation and try **跑一组合成多仪器识别**. It generates eight files, runs their readers and flags the raw Princeton spectrum. Try **跑一组合成批量分析** to analyze four records and see why two need more evidence before reporting diffusion coefficients.

| Request | Result |
|---|---|
| Identify each attached file and check the units | [Eight instrument families](Instruments.md) with model and format evidence, including unknown or export-only cases |
| Process these files independently | [Batch summary](examples/batch/analysis.xlsx) with failures, duplicate hashes, screening and suggested next steps |
| Show only the exceptions, then refit file 3 | Versioned child results, separate from same-cell joint fitting |
| Check the expert feedback | [Optional inline review](examples/review.mjs) and a manual log tied to one result hash. Revisions start unreviewed |

**File support depends on the layout.** BioLogic MPR/MPT, Princeton VersaStudio PAR, Gamry DTA and Zahner ISM have dedicated readers. Raw PAR impedance is inspection-only. Use calibrated Graph View exports. Metrohm Autolab and CH Instruments use tabular exports. For Neware or LAND use point-by-point exports for quantitative analysis. A suffix alone never verifies the instrument.

[中文使用与仪器支持表](Instruments.md) · [合成结果](examples/instruments/result.json) · [Windows offline ZIP](https://github.com/xilaixue/Electrochemical-analysis/releases/download/v1.6.0/BioLogic-OpenCode-v1.6.0-Windows-x64-Python311.zip)

## Scientific decisions in chat

A GITT pulse can look linear in √t and still violate the short-time approximation. In the [finite diffusion example](examples/gitt-finite/result.json), the candidate line gives Fo ≈ 0.785. Joint inversion of the pulse and relaxation gives Fo ≈ 0.800 and recovers the simulated D of 8.00 × 10⁻⁹ cm²/s. A request to use only the short-time formula returns a reason for withholding D.

[Decision rules and open-source comparisons](Science.md) · [Codex entry](.agents/skills/electrochemistry/SKILL.md) · [OpenCode entry](.opencode/skills/analyze-biologic/SKILL.md) · [Offline ZIP and checksum](https://github.com/xilaixue/Electrochemical-analysis/releases/tag/v1.6.0)

| Host | Start in your existing conversation |
|---|---|
| Codex CLI / IDE | Open the project, select `electrochemistry` in `/skills` or type `$electrochemistry`. The trusted local fallback uses the same Python implementation as MCP. |
| OpenCode | Use a natural-language request or `/electrochem 跑一组合成有限扩散 GITT` after registration. |
| Other agents | Use [stdio MCP or the local HTTP interface](Chat_Integration.md) and [tool schema](examples/tool.json). Render the returned message and attachments inline. |

For a Windows project that uses only Codex, run `py -3.11 -I -B -X utf8 install.py --codex-only --project "D:\Research"` from the extracted offline package. Replace the example path with an existing project. For a trusted checkout, use `--runtime-only` and open the package root. Use the Python 3.11 environment below on Linux.

## Same-cell EIS series

Read measurement conditions directly from EC-Lab files, use reviewed material and temperature ranges to seed a fit, and estimate explicitly shared parameters in one complex least-squares problem. The same chat can request missing inputs, ask for confirmation before locking parameters and compare versions.

- [Guide and data contract](Joint_EIS.md) · [Three-spectrum demo](examples/joint/message.json) · [Raw synthetic MPR](demo/DEMO-06_PEIS.mpr) · [Numerical results](examples/joint/result.json)
- In the current chat, try “跑一组合成多谱 EIS 联合拟合”。For measured data, try “先读取这批 MPR 的测试信息，核对是否同芯，逐谱列出温度、SOC、循环和缺项，暂时不拟合。”
- Windows users with an existing project can run **upgrade.cmd** from the offline ZIP, select the project and reload OpenCode. The program preserves existing connection settings. Check the negative electrode mapping and review the new dictionary fields before use.

![Synthetic global fit of three impedance spectra](examples/joint/plot.png)

## Scientific basis

The method guide follows **A. J. Bard and L. R. Faulkner, _Electrochemical Methods: Fundamentals and Applications_, 2nd ed., Wiley (2001)**, [ISBN 0-471-04372-9](https://search.worldcat.org/isbn/9780471043720). Section numbers and printed pages refer to that edition. Key checks include current polarity, charging transients, uncompensated resistance, the Cottrell time window and the Warburg coefficient convention.

Each analysis with result tables provides a short review prompt and a section guide in chat, JSON, Excel and HTML. [Methods.md](Methods.md) distinguishes textbook background, battery-specific models and project screening thresholds. The GITT and PITT estimates depend on the confirmed experiment, length scale and boundary conditions. **Ecell alone cannot support a three-electrode working-electrode diffusion estimate.** The tool works offline and includes no textbook pages.

## Synthetic examples

| Prompt in an existing chat | What to check | Output |
|---|---|---|
| 跑一组合成 EIS，给我拟合图和参数。 | Compare the two files, then inspect residuals | [Initial fit](examples/turn1) · [Refit](examples/turn2) |
| 跑一组合成有限扩散 GITT。 | Compare the short-time screen with a finite slab fit | [Pulse and relaxation](examples/gitt-finite) |
| 跑一组合成循环。 | Inspect capacity, efficiency, retention and incremental capacity | [Three cycles](examples/cycling) |
| 跑一组合成 GITT。 | See why the apparent diffusion coefficient is withheld until assumptions are confirmed | [Initial](examples/gitt) · [Planar example](examples/gitt-slab) |
| 跑一组合成 PITT。 | Check the decay window, electrode geometry and the potential before the first step | [Initial](examples/pitt) · [Planar example](examples/pitt-slab) |
| 跑一组合成 CV。 | Examine both cycles, peak positions and separation | [Peak analysis](examples/cv) |
| 跑一组合成 CA，检查 1–10 s 的 Cottrell 线性。 | Verify the step clock, signed slope and background | [Cottrell analysis](examples/ca) |

All example inputs are generated by code. The [validation record](Verification.md) also reports an independent check against 14 publicly available MPR/MPT pairs. These parsing checks do not establish physical accuracy for an untested cell.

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
| PEIS / GEIS | Complex nonlinear least squares, circuit candidates, frequency exclusions, linear consistency, regularized DRT and conditional frequency holdout |
| GITT / PITT | Pulse and step segmentation, regression windows, equilibrium and time-scale tests, finite slab inversion and explicit refusal cases |
| CV / LSV | Sweep branches, polarity-aware peak detection, baseline sensitivity, scan-rate scaling, optional semi-integrals and Tafel windows |
| GCPL | Cycle boundaries, charge, energy when cell voltage is available, efficiency, retention and dQ/dV |
| HPPC / CA / CP / OCV | Pulse resistance, step summaries, integrated charge or an optional CA Cottrell fit |

Technique labels and waveform evidence are reported together. Ambiguous protocols need review. A paired-file mismatch blocks fitting. Diffusion coefficients require a compatible experiment, geometry and numerical checks. Impedance arcs need independent evidence for physical attribution.

## Quick start

**Linux with Python 3.11** — run from the repository root.

~~~bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -I -B .opencode/skills/analyze-biologic/scripts/main.py selftest
.venv/bin/python -I -B check_chat.py
.venv/bin/python -I -B check_api.py
.venv/bin/python -I -B check_joint.py
.venv/bin/python -I -B check_science.py
.venv/bin/python -I -B check_install.py
~~~

For direct analysis, leave the original measurement unchanged and supply its full MPT export when available.

~~~bash
.venv/bin/python -I -B .opencode/skills/analyze-biologic/scripts/main.py analyze sample.mpr --reference sample.mpt
~~~

**Offline Windows x64** — the Windows release ZIP includes all 14 pinned wheels. Extract it and run **install.cmd** under the account running OpenCode. For a source checkout, prepare the dependencies on a connected computer with Python 3.11+ and pip. The helper uses the hashes in [wheels.json](wheels.json). If you already have the matching wheels, use the local copy option.

~~~bash
python prepare_wheels.py
python prepare_wheels.py --check
~~~

Copy the whole source tree, including the generated wheels directory and the hidden .opencode and .agents directories, to the offline machine. Run **install.cmd** with CPython 3.11 x64 installed. Choose the existing OpenCode project, then reload that project. The source tree excludes the third-party wheel binaries.

## 中文快速上手

先说“跑一组合成多仪器识别”，第 2 份应提示校准。再试“跑一组合成批量分析”，追问“只看需要处理的项”。实测时上传多份文件后直接说“按文件分别分析，列出异常、原因和补测建议”。[仪器格式、人工复核及前端接入](Instruments.md)。

Codex 可用 `/skills` 选择 `electrochemistry`，OpenCode 可用 `/electrochem`，两端也可直接提问。例如“跑一组合成有限扩散 GITT，先判断能不能报 D，再解释原因。”接着问“保持同一数据，强制只用解析公式，指出哪一项假设失败。”详细操作与验证边界见 [Science.md](Science.md)。

已有项目用离线包内的 **upgrade.cmd**。新项目用 **install.cmd**。在对话中指定共享项、逐谱初值和边界。需要固定时，程序等待本人提供数值并另行确认。多文件身份冲突会阻止合并。[多谱使用说明及后端字段](Joint_EIS.md) 提供可直接复用的对话示例。

1. 使用 [Releases](https://github.com/xilaixue/Electrochemical-analysis/releases) 的 Windows x64 离线 ZIP 时，解压后直接进入第 2 步。仅下载源码时，在联网准备机执行 `python prepare_wheels.py`。已有离线依赖包时，改用 `python prepare_wheels.py --from-dir "D:\BioLogicChat\wheels"`。
2. 把包含 wheels 和隐藏目录 .opencode、.agents 的完整项目复制到已有 CPython 3.11 x64 的 Windows 离线机。双击 `install.cmd`，填入实际运行 OpenCode 的项目目录。详见[安装说明](START.txt)。
3. 在原对话发“跑一组合成 EIS，给我拟合图和参数”，随后说“只保留 1–10000 Hz，改成等权，和上次比较”。实测文件可通过原聊天附件入口提交，配对时使用同次 MPR 和全量 MPT。
4. 有自研前端时，将工具返回的 Markdown、图和下载附件放入同一条助手消息。示例见[聊天接入说明](Chat_Integration.md)和[消息渲染代码](examples/inline.mjs)。

The [skill definition](.opencode/skills/analyze-biologic/SKILL.md) and [stdio MCP server](.opencode/skills/analyze-biologic/scripts/chat.py) work together. A chat host must provide authenticated attachment URLs and separate user workspaces. Optional [archive integration](Archive_Integration.md) is disabled by default. The assistant can stage a draft. Only a separate human approval workflow can submit it.

## Data handling

Use synthetic data for public examples. Keep measurement files, runtime settings, credentials and private reports outside version control. The software processes saved measurements only. It does not control instruments. Review [the validation limits](Verification.md) before applying the results to a new instrument or protocol.
