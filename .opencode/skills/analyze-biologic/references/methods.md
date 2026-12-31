# 分析口径与复核边界

所有自动阈值是本项目的筛查起点，不能替代团队方法验证。导入后比较 EC-Lab 同一记录的完整导出。频率 Hz，时间 s，电位 V，电流 mA，电量 mAh，阻抗 Ω。CSV 数据行从 1 开始，不计 MPT 头部。分析采用原始顺序。每个源文件计算 SHA256。MPR v0、2、3、10、11 仅支持已列出的记录布局与列号。数据字典负责命名与业务映射，不控制二进制字节宽度。未支持版本、列号或不匹配的总长度停止。可单独分析 EC-Lab 导出的 MPT。

## 理论依据与代码对照

本版以 Allen J. Bard 和 Larry R. Faulkner 的 *Electrochemical Methods: Fundamentals and Applications* 第 2 版为理论参考（Wiley，2001，[ISBN 0-471-04372-9](https://search.worldcat.org/isbn/9780471043720)）。下表页码为书内印刷页码。表中将教材原理、程序实现和实验限制分开，电池专用模型的资料列在表后。

| 方法 | 第二版章节及页码 | 如何检查输出 |
|---|---|---|
| 电位通道、欧姆降 | §1.3.4，pp. 24–28 | `eclab_io.read` 区分 Ewe 和 Ecell。核实参比位置、接线及已有补偿，保留原始电位。 |
| 充电背景 | §1.2.4，pp. 14–18，式 1.2.15 | `verify.selftest` 用理想串联 RC 扫速响应核对单位与时间常数。仅有充电电流时不应检出成对氧化还原峰。 |
| CV、LSV | §1.3.4，p. 25，§3.4，pp. 102–103，§6.2、6.5，pp. 233、239–243 | `domain.cv` 核对电流约定、扫向和峰对。反扫基线可受正扫电流影响，未补偿电阻也会增大峰间距。`domain.basic` 仅在指定窗口拟合 Tafel 斜率。 |
| EIS | §§10.1–10.4，pp. 368–388，式 10.2.27 | `eis.predict` 定义电路，`eis.fit_spectrum` 输出拟合参数和换算的 σ。复核小扰动、稳态与接线。电路拟合无法单独证明反应归属。 |
| GITT、恒流脉冲 | §4.4，pp. 148–153，§§8.1–8.2，pp. 305–311 | 从通量边界和电位响应理解恒流脉冲。`domain.pulses` 使用短时平板模型，核实前后静置与早期瞬态。 |
| PITT、CA | §4.4，pp. 148–153，§5.2，pp. 161–164，式 5.2.11 | `domain.cottrell` 检查电位阶跃下的半无限线性扩散，`domain.pitt` 检查有限平板的长时衰减。两个时间区的自变量和适用边界不同。 |
| 开路及静置 | §2.1，pp. 44–46 | `domain.tail` 给出末端漂移。需另行确认读数已接近平衡。 |

**电池模型和筛查规则。** GITT 的方法来源见 [Weppner 与 Huggins，1977](https://doi.org/10.1149/1.2133112)。下文用有效平板长度和电位对时间平方根的斜率，几何与误差见 [Kang 与 Chueh](https://doi.org/10.1149/1945-7111/ac3940)。PITT 对照 [BioLogic AN70 式 8](https://biologic.net/wp-content/uploads/2021/06/an70_eis_gitt_pitt_4.pdf#page=3)，本程序取自然对数，直接使用带符号的负斜率。线性 KK 参考文献见文末。拟合窗口、阈值、自动选模和分段规则由本项目定义，须按实验协议验证。

**通道检查。** [BioLogic 对工作电极与整电池电压的说明](https://www.biologic.net/topics/not-negative-not-positive-negative-and-positive-full-cell-control-a-holistic-view-of-battery-performance/)将 Ewe 与 Ewe−Ece 区分。两列并存时优先用 Ewe，CSV 同时保留两列。仅有 Ecell 或 Ewe−Ece 时用整电池电压描述时域波形。此时指定 three_electrode 也不会给出单电极 Dapp。对照时两份时域数据的主电位通道不一致则暂停拟合。仅凭 Ewe 列名无法证明具备独立参比，仍需按实际接线确认。

**离线复核。** 当分析产生数据表，`result.json` 的 `method_basis`、聊天消息的 `meta.method_basis`、工作簿的“方法依据”和本地 HTML 报告会保留章节、复核提示与相关来源。程序不会联网检索教材或下载文献。未知方法、只读检查或配对失败时不添加拟合依据。

## 自动识别

仪器的技术 ID 或 MPT 标题确定原始测试类型。频率与复阻抗、脉冲静置结构、电位阶跃和扫向分别提供证据。GCPL、CP、CA、MB 是仪器技术，波形只能说明 GITT、HPPC 或 PITT 的可能性。单个脉冲、短脉冲、叠加工步、嵌入交替电位阶跃及跨文件序列需确认。用 rows 指定连续数据行，必要时先分段。记录不全时不自动拼接多个文件。多种识别不等于任意技术均有物理拟合。

若没有实测电流且存在 dq/mAh，按 I = 3600 Δq/Δt 换算区间平均电流，缺少 Δt 的点保留空值。控制电流不当作实测值。按少量采样点积分仅覆盖观测时间段。导出同时提供设备 dq 求和与区间梯形积分时须区分两者。首行、长停测、重复时间和工步切换附近先看原始点。

## EIS

- 由 −Im(Z) 取负得到物理虚部。若只有模相，按度数恢复。Nyquist 纵轴画 −Im Z，复残差使用物理虚部。channel 选择 we、ce 或 cell，后两者必须有独立 Zce 或 Zwe-ce 列。圈号、Ns、非频扫间隔及频率回跳用于拆谱，复核递增频扫或重复频率。可指定 spectra、fmin_Hz、fmax_Hz、exclude_Hz。无效点、仪器错误点和窗口外的点不参与拟合，见 impedance.used。
- 复数最小二乘同时回归实部和虚部。默认对两分量分别除以 |Z|，uniform 为等权。相对 RMS = 100 √mean(|Zobs−Zfit|²/|Zobs|²)。AICc 用 2N 实数残差，同谱同权同窗比较。正值参数以 log10 优化，n 范围 0.15 至 1。最多四个初值。local_se 来自局部雅可比近似，未含模型选择、工况漂移及几何误差，病态时留空。R0 为串联电阻，不强行归因。双 RQ 无支路约束时按峰频降序排列。若共享或固定支路参数，保留传入的支路编号，顺序反转时提示复核。峰频比小于 5 是项目试用复核阈值，须在目标体系独立验证。
- 横线表示串联，RC 为 R 并联 C，RQ 为 R 并联 Q(jω)^n 对应的 CPE。Z_W = W/√(jω)。Randles 表示 (R + Z_W) 并联 CPE。L 为串联电感，仅在相应模型出现。本程序采用 Z_W = W/√(jω)，教材式 10.2.27 采用 Z_W = σ(1−j)/√ω，故 σ = W/√2。含 W 的电路在 eis 表输出 sigma_ohm_s-0.5（Ω·s⁻⁰·⁵）。这是同一参数的换算，拟合自由度不变。不可直接从 σ 得出材料扩散系数。自动选择基于有限电路集合，需复核拓扑和未覆盖的频段。没有承诺复现 ZFit 默认电路、权重和优化器。
- KK 是带串联电阻、电感、逆频项和正负 Debye 支路的线性一致性筛查。时间常数按频率上下限倒数在对数域分布，M 从约每十倍频 2 支起至 min(50,N−4)，μ 低于 0.85 时止。起点经过调整，不能宣称等同其他软件的标准实现。少于 10 点或跨不到一个数量级时不判。RMS 超 2% 或单点超 5% 提醒复核。未通过时不据此删点或推断唯一机理。

## 新增的模型和限制

- 详细边界条件、级数方程、正则化和误差尺度见仓库 Science.md。Agent 的逐段判读指南在技能目录 references/science.md。不要把有限反演前的候选线性窗 R² 当成有限模型本身的拟合优度。有限模型读取 inverse 中的训练误差、留出误差和可辨识性。
- GITT 和 PITT 仅针对局部线性、常 D 的单相平板。diffusion_model=auto 先检验解析假设，不满足且具备条件时反演有限平板。使用 analytic 或 finite_slab 可指定模型。相变或界面动力学干扰时设置 phase_risk 或 kinetic_risk，停止定量。无可靠时钟时不作 PITT 有限反演。
- EIS 查 eis 表的 conditional_check、holdout_rms_pct、delta_aicc、drt_status 与 drt_peak_Hz。留频点在 impedance 表，三档敏感性在 drt 表。CV 读 branches 的 baseline_stable 和 cv_scaling 的 b，半积分需 cv_semiintegral=true。GCPL 用 cycles、ica 表，电流正负由 charge_sign 指定。无电芯电压依据时不推算全电池能量。
- 每个判断的适用性、限制和下一步实验见 decisions。中等置信度、数据质量提示和人工确认优先于数值筛查。

## GITT、PITT 与脉冲

- system 支持 unknown、insertion_half、three_electrode、full_cell、li_li、li_cu、blocking、other。仅已确认嵌入半电池或已选单电极的三电极体系、平板单相近似成立且有效长度有依据时计算 Dapp。锂金属沉积/剥离、LFP 两相平台、复合多孔电极等情形慎用。三电极时间域取 Ewe，不能用阻抗通道选项更换其电位。有效长度由用户确认。不要把涂布层总厚度、粒径、半径或几何面积任意代换。
- GITT 以静置段最后 20%（至少 3 点）中位电位估计 E0 和 E1。记录首点跳变、采样间隔、外推截距与电流极化。跳变包含瞬态和采样延迟，不等同纯欧姆降。以 E 对 √t 斜率 k 拟合，默认比较最多 28 个脉冲内候选窗，可指定 gitt_window_s。短时筛查通过后再检查该斜率能否预测弛豫。Dapp = 4/π × [L(E1−E0)/(τ k)]²，L 用 cm。平板等效长度可按活性物体积/有效界面面积计算并换算为 μm。检查静置漂移、极性、点数、恒流性、R² 和 Dτ/L²。首点作为时间原点，只有可信的 step time 才做补偿。采样延迟影响大时不要引用 D。
- PITT 用逐步背景校正后的 ln|I/mA| 对时间回归，默认每阶的 45%–90%，可指定 pitt_window_s、background_mA、noise_mA。单面扩散、背面阻挡平板 Dapp = −4L² × slope/π²，衰减时间常数为 −1/slope。首阶需 initial_V。核对小阶跃、拟合电位稳定、噪声、同号、长时区和衰减跨度。界面动力学或副反应主导时不作本征扩散解释。
- 解析扩散窗至少 8 点，默认 R² ≥ 0.98、静置漂移 ≤ 0.1 mV/min、|ΔEs| ≥ 0.2 mV、GITT Fo ≤ 0.1、PITT 阶跃 ≤ 30 mV。用户可按仪器量程和已验证协议修改。所有滴定均需 confirm_titration 确认，指定方法不代表确认实验。planar_confirmed 必须由人确认。segments 按一基序号覆盖单步参数。
- HPPC 仅输出脉冲基线、极化与观测窗内指定时刻的 ΔV/ΔI。按首个可见脉冲点计时，必要时用 step time。默认 1、10、30 s 线性插值。没有完整 HPPC 规程、SOC 标定和温度信息时不报功率能力。

## CA 与 Cottrell 窗口

CA 默认给出工步摘要。指定 `cottrell_window_s=[1,10]` 时，对每阶窗口内的正时间点拟合 I = a/√t + b。时间用 s，电流用 mA，a 的单位为 mA·√s，b 的单位为 mA。b 是诊断背景的自由截距。本程序不会仅凭直线或高 R² 反推 D。定量解释还需要反应电子数、有效面积、本体浓度、扩散控制、平面几何与无明显对流等独立依据。早期双电层和后期有限扩散均可能影响结果。

使用仪器 `step time/s`。缺列时须先取单一阶跃，再提供已确认的 `ca_delay_s`（首个采样点距阶跃的秒数），不自动以首个记录点为时间零点。对重复时间、换向、噪声底、明显电位漂移和缺失值给出复核原因。每窗至少 6 点，斜率方向与线性未通过时 `screen_pass=false`，即使保留拟合数值也只作诊断。自动判为 PITT 的数据需先确认实验目的，不能将长时指数窗套入 Cottrell 模型。

## CV 和补充技术

`voltammetry_sign` 只用于 CV 寻峰和 LSV 的 Tafel 窗口筛选，默认 `anodic_positive`。若文件以还原电流为正，设置 `cathodic_positive`，与第二版 p. 25 所示约定一致。仅改变分支判定，原始电流、基线、净峰电流、图、CSV 和电量沿用文件符号。不得仅因采用这本教材而更改实测数据的约定。峰序异常时保留带符号的 ΔEp 并提示复核，图中升降支指电位方向。

CV 按电位换向识别分支。用 Savitzky–Golay 平滑定位候选，原始点读取极值。默认无基线，linear 以窗口两端少量点的中位数连线。分别指定 oxidation_V、reduction_V、prominence_mA 和 smooth。循环编号优先用文件列，无圈号时每两支推定一圈。仅同圈各有一个候选时暂配对，需核对同一反应。需复核接线与电流约定。直线基线不等价于延拓正扫的法拉第背景，峰的算术中点不能自动解释为形式电位。未实现自动多扫速动力学定量、DRT 或物相反演。

GCPL、CA、CP、OCV、MB 非频扫部分给工步、时间、电压、电流、积分电量和末段漂移。LSV 指定 anodic_V 或 cathodic_V 后按电流符号拟合 E 对 log10|I/mA| 的斜率，给出 mV/dec 与跨度。所选区间须以活化控制为主，反向反应、电阻压降与传质影响应足够小。Tafel 是分析方法，无法靠任意扫描唯一确定腐蚀实验。不得自动外推腐蚀电流和腐蚀速率。

## 复核资料

- BioLogic AN70，GITT、PITT、EIS 条件与表观值 https://www.biologic.net/documents/determination-diffusion-coefficient-inserted-species-host-electrode-eis-pitt-gitt-techniques-an70/
- Kang & Chueh，GITT 系统误差 https://doi.org/10.1149/1945-7111/ac3940
- GITT 斜率法与直接拟合模型的比较 https://doi.org/10.1021/acsaem.1c02218
- BioLogic AN14，等效电路选择 https://www.biologic.net/documents/eis-equivalent-circuit-electrochemistry-battery-application-note-14/
- 线性 KK 方法与 μ https://doi.org/10.1016/j.electacta.2014.01.034
- 文件字段与测试数据 https://github.com/dgbowl/yadg/tree/main/tests/test_x_eclab 、https://github.com/echemdata/galvani 、https://openreadout.github.io/openreadout/formats/biologic-eclab.html
