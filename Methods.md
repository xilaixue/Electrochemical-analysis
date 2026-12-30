# 分析口径与复核边界

所有自动阈值是 v1 筛查起点，不能替代团队方法验证。导入后比较 EC-Lab 同一记录的完整导出。频率 Hz，时间 s，电位 V，电流 mA，电量 mAh，阻抗 Ω。CSV 数据行从 1 开始，不计 MPT 头部。分析采用原始顺序。每个源文件计算 SHA256。MPR v0、2、3、10、11 仅支持已列出的记录布局与列号。数据字典负责命名与业务映射，不控制二进制字节宽度。未支持版本、列号或不匹配的总长度停止。可单独分析 EC-Lab 导出的 MPT。

## 自动识别

仪器的技术 ID 或 MPT 标题确定原始测试类型。频率与复阻抗、脉冲静置结构、电位阶跃和扫向分别提供证据。GCPL、CP、CA、MB 是仪器技术，波形只能说明 GITT、HPPC 或 PITT 的可能性。单个脉冲、短脉冲、叠加工步、嵌入交替电位阶跃及跨文件序列需确认。用 rows 指定连续数据行，必要时先分段。记录不全时不自动拼接多个文件。多种识别不等于任意技术均有物理拟合。

若没有实测电流且存在 dq/mAh，按 I = 3600 Δq/Δt 换算区间平均电流，缺少 Δt 的点保留空值。控制电流不当作实测值。按少量采样点积分仅覆盖观测时间段。导出同时提供设备 dq 求和与区间梯形积分时须区分两者。首行、长停测、重复时间和工步切换附近先看原始点。

## EIS

- 由 −Im(Z) 取负得到物理虚部。若只有模相，按度数恢复。Nyquist 纵轴画 −Im Z，复残差使用物理虚部。channel 选择 we、ce 或 cell，后两者必须有独立 Zce 或 Zwe-ce 列。圈号、Ns、非频扫间隔及频率回跳用于拆谱，复核递增频扫或重复频率。可指定 spectra、fmin_Hz、fmax_Hz、exclude_Hz。无效点、仪器错误点和窗口外的点不参与拟合，见 impedance.used。
- 复数最小二乘同时回归实部和虚部。默认对两分量分别除以 |Z|，uniform 为等权。相对 RMS = 100 √mean(|Zobs−Zfit|²/|Zobs|²)。AICc 用 2N 实数残差，同谱同权同窗比较。正值参数以 log10 优化，n 范围 0.15 至 1。最多四个初值。local_se 来自局部雅可比近似，未含模型选择、工况漂移及几何误差，病态时留空。R0 为串联电阻，不强行归因。双 RQ 按峰频由高到低排序。
- 横线表示串联，RC 为 R 并联 C，RQ 为 R 并联 Q(jω)^n 对应的 CPE。Z_W = W/√(jω)。Randles 表示 (R + Z_W) 并联 CPE。L 为串联电感，仅在相应模型出现。W 系数与按 (1−j)/√ω 定义的 σ 相差 √2。自动选择基于有限电路集合，需复核拓扑和未覆盖的频段。没有承诺复现 ZFit 默认电路、权重和优化器。
- KK 是带串联电阻、电感、逆频项和正负 Debye 支路的线性一致性筛查。时间常数按频率上下限倒数在对数域分布，M 从约每十倍频 2 支起至 min(50,N−4)，μ 低于 0.85 时止。起点经过调整，不能宣称等同其他软件的标准实现。少于 10 点或跨不到一个数量级时不判。RMS 超 2% 或单点超 5% 提醒复核。未通过时不据此删点或推断唯一机理。

## GITT、PITT 与脉冲

- system 支持 unknown、insertion_half、three_electrode、full_cell、li_li、li_cu、blocking、other。仅已确认嵌入半电池或已选单电极的三电极体系、平板单相近似成立且有效长度有依据时计算 Dapp。锂金属沉积/剥离、LFP 两相平台、复合多孔电极等情形慎用。三电极时间域取 Ewe，不能用阻抗通道选项更换其电位。有效长度由用户确认。不要把涂布层总厚度、粒径、半径或几何面积任意代换。
- GITT 以静置段最后 20%（至少 3 点）中位电位估计 E0 和 E1。记录首点跳变、采样间隔、外推截距与电流极化。跳变包含瞬态和采样延迟，不等同纯欧姆降。以 E 对 √t 斜率 k 拟合，默认脉冲时长 τ 的 10%–65%，可指定 gitt_window_s。Dapp = 4/π × [L(E1−E0)/(τ k)]²，L 用 cm。平板等效长度可按活性物体积/有效界面面积计算并换算为 μm。检查静置漂移、极性、点数、恒流性、R² 和 Dτ/L²。首点作为时间原点，只有可信的 step time 才做补偿。采样延迟影响大时不要引用 D。
- PITT 用逐步背景校正后的 ln|I/mA| 对时间回归，默认每阶的 45%–90%，可指定 pitt_window_s、background_mA、noise_mA。单面扩散、背面阻挡平板 Dapp = −4L² × slope/π²，衰减时间常数为 −1/slope。首阶需 initial_V。核对小阶跃、拟合电位稳定、噪声、同号、长时区和衰减跨度。界面动力学或副反应主导时不作本征扩散解释。
- 默认筛查含 6 点、R² ≥ 0.98、静置漂移 ≤ 0.1 mV/min、|ΔEs| ≥ 0.2 mV、GITT Fo ≤ 0.1、PITT 阶跃 ≤ 30 mV。用户可按仪器量程和已验证协议修改。除明确指定方法外，自动识别的滴定用 confirm_titration 确认。planar_confirmed 必须由人确认。segments 按一基序号覆盖单步参数。
- HPPC 仅输出脉冲基线、极化与观测窗内指定时刻的 ΔV/ΔI。按首个可见脉冲点计时，必要时用 step time。默认 1、10、30 s 线性插值。没有完整 HPPC 规程、SOC 标定和温度信息时不报功率能力。

## CV 和补充技术

CV 按电位换向识别分支。用 Savitzky–Golay 平滑定位候选，原始点读取极值。默认无基线，linear 以窗口两端少量点的中位数连线。分别指定 oxidation_V、reduction_V、prominence_mA 和 smooth。循环编号优先用文件列，无圈号时每两支推定一圈。仅同圈各有一个候选时暂配对，需核对同一反应。扫描电流正负约定与接线需复核。未实现自动多扫速动力学定量、DRT 或物相反演。

GCPL、CA、CP、OCV、MB 非频扫部分给工步、时间、电压、电流、积分电量和末段漂移。LSV 指定 anodic_V 或 cathodic_V 后按电流符号拟合 E 对 log10|I/mA| 的斜率，给出 mV/dec 与跨度。Tafel 是分析方法，无法靠任意扫描唯一确定腐蚀实验。不得自动外推腐蚀电流和腐蚀速率。

## 复核资料

- BioLogic AN70，GITT、PITT、EIS 条件与表观值 https://www.biologic.net/documents/determination-diffusion-coefficient-inserted-species-host-electrode-eis-pitt-gitt-techniques-an70/
- Kang & Chueh，GITT 系统误差 https://doi.org/10.1149/1945-7111/ac3940
- GITT 模型与斜率法 https://doi.org/10.1021/acsaem.1c02218
- BioLogic AN14，等效电路选择 https://www.biologic.net/documents/eis-equivalent-circuit-electrochemistry-battery-application-note-14/
- 线性 KK 方法与 μ https://doi.org/10.1016/j.electacta.2014.01.034
- 文件字段与测试数据 https://github.com/dgbowl/yadg/tree/main/tests/test_x_eclab 、https://github.com/echemdata/galvani 、https://openreadout.github.io/openreadout/formats/biologic-eclab.html
