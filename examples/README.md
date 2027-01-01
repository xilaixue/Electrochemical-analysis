# 在现有对话复算合成样本

批量示例含对话消息、汇总 JSON 和 Excel。子版本编号只在生成它们的原会话有效。可在自己的对话中运行相同提示词以继续重算。仪器输入由[合成记录生成器](../.opencode/skills/analyze-biologic/scripts/device_examples.py)和 BioLogic 样例生成器现场生成。

每个单文件或联合拟合示例都有同一轮对话的 `message.json`、`result.json`、`series.csv`、`plot.png`、`analysis.xlsx` 和离线 `report.html`。示例 HTML 引用同目录的 plot.png，请一起下载。实际运行时的报告内嵌图片，可单独打开。消息中的附件地址演示宿主路由。直接查看时请用下表的文件链接。常规输入由 [生成函数](../.opencode/skills/analyze-biologic/scripts/verify.py) 构造，[demo](../demo) 保存了 2 个 MPR 和 8 个 MPT。不要将样例当作实测数据上传或登记。

| 输入到原对话框的内容 | 预期结果 | 复核文件 |
|---|---|---|
| 跑一组合成多仪器识别。 | 8 份合成记录。原始 PAR 阻抗暂停定量 | [消息](instruments/message.json) · [Excel](instruments/analysis.xlsx) |
| 跑一组合成批量分析。 | 4 份独立分析，第 2、3 份缺少滴定和几何证据 | [消息](batch/message.json) · [Excel](batch/analysis.xlsx) |
| 跑一组合成有限扩散 GITT。 | 短时近似不成立。已知 10 μm 平板的反演值约 8.00 × 10⁻⁹ cm²/s | [图](gitt-finite/plot.png) · [JSON](gitt-finite/result.json) · [消息](gitt-finite/message.json) |
| 跑一组合成循环。 | 三圈 CE 均约 98%，第 3 圈放电容量保持率约 98% | [图](cycling/plot.png) · [JSON](cycling/result.json) · [消息](cycling/message.json) |
| 跑一组合成多谱 EIS 联合拟合。 | 159 个频点，共享 n1，三个温度工况独立估计 R0 | [图](joint/plot.png) · [JSON](joint/result.json) · [消息](joint/message.json) |
| 跑一组合成 EIS，给我拟合图和参数。 | 67 个频点，MPR/MPT 一致，R₀ 约 4.20005 Ω | [图](turn1/plot.png) · [Excel](turn1/analysis.xlsx) · [消息](turn1/message.json) |
| 只保留 1–10000 Hz，改成等权，和上次比较。 | 保留 38 点，排除 29 点。权重和窗口均改变，不可凭 RMS 直接认定结果更好。 | [图](turn2/plot.png) · [Excel](turn2/analysis.xlsx) · [消息](turn2/message.json) |
| 跑一组合成 GITT。 | 3 个脉冲，缺少体系、几何与协议确认时保留空值 | [图](gitt/plot.png) · [JSON](gitt/result.json) |
| 仅对这组合成 GITT 确认嵌入型半电池、单相平板近似和滴定协议，有效长度 10 μm。 | 设定下的 Dapp 约 5.093 × 10⁻¹⁰ cm²/s | [图](gitt-slab/plot.png) · [Excel](gitt-slab/analysis.xlsx) · [JSON](gitt-slab/result.json) |
| 跑一组合成 PITT。 | 3 阶，衰减时间常数 50 s，Dapp 留空 | [图](pitt/plot.png) · [JSON](pitt/result.json) |
| 仅对这组合成 PITT 确认嵌入型半电池、单相平板近似和滴定协议，有效长度 10 μm，阶跃前电位 3.00 V。 | 设定下的 Dapp 约 8.106 × 10⁻⁹ cm²/s | [图](pitt-slab/plot.png) · [Excel](pitt-slab/analysis.xlsx) · [JSON](pitt-slab/result.json) |
| 跑一组合成 CV。 | 两圈，氧化峰 3.60 V、还原峰 3.40 V，峰间距 200 mV | [图](cv/plot.png) · [Excel](cv/analysis.xlsx) · [JSON](cv/result.json) |
| 跑一组合成 CA，检查 1–10 s 的 Cottrell 线性。 | 91 点，斜率 0.120 mA·√s，截距 0.005 mA，不推算扩散系数 | [图](ca/plot.png) · [Excel](ca/analysis.xlsx) · [JSON](ca/result.json) |

### 怎样核对

先在原对话发起对应方法的演示，再在同一条分析分支追问。GITT 和 PITT 来自不同的数学波形，不代表同一样品。示例几何参数只用于已知答案测试。两次滴定复算仍保留基于波形推断的复核提示。运行时不读取预计算结果。

在已安装依赖的 Python 3.11 环境，从仓库根目录执行 `python -I -B -X utf8 make_examples.py generated-examples`，目标目录须尚未创建。脚本只生成合成输入，使用临时分析工作区，并按原对话工具的结构化参数复算。每次产生新的运行编号、时间及附件地址。优先核对输入哈希、父版本、窗口与参数值。受浮点环境和字体影响，图片与文件可以不逐字节相同。

[public-pairs.json](public-pairs.json) 单独记录公开样本的摘要与读取器检查结果，详见[验证记录](../Verification.md)。该文件不包含公开样本的原始数据。
