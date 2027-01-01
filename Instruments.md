# 在同一条对话中识别、分析和复核

打开已有项目，直接发“跑一组合成多仪器识别”。预期出现 [8 份记录](examples/instruments/message.json)，其中第 2 份需要重新导出。接着发“跑一组合成批量分析”，再发“只看要我处理的文件”。[这批样例](examples/batch/result.json) 里的两份滴定记录都缺样品依据，系统应暂停定量并保留原因。演示使用独立生成的数据，无法绑定或写入真实电芯。

## 拿到实测数据后

1. 先说“先识别这些附件，列出仪器、方法、数据点数和缺项，暂不拟合”。仪器来源依次核对文件签名、明确的仪器头和列定义。没有充分证据时保留 Unknown。候选厂商与已识别厂商分列。没有型号就保留空值。
2. 说“按文件独立分析，只列要复核的项，给我 Excel”。一个批次最多 128 个输入。同目录同名且无歧义的 MPR/MPT 作为一组校验。上传件按原名配对，跨目录同名文件请分批或显式提供配对。源文件重复时列出首个相同内容的序号。读取失败的项给出原因，不代入示例。
3. 说“展开第 3 个文件，给我证据和下一步实验”。如果上一步只做清点，再说“分析第 3 个文件”。之后按需限定频段、峰窗或工步。每次重算产生子版本，批次 JSON 与 Excel 保留初次结果。重新查看原批次能看见原版本新增的复核状态。新版本从对应消息继续。
4. 确认是同一电芯的多份 EIS 后，明确提出联合拟合和共享参数。按 [联合拟合说明](Joint_EIS.md) 核对测试条件，特别是跨设备时的接线、补偿、激励和参比。多设备对比或同名文件均不能证明同芯。

## 数据读取范围

| 厂商 | 可读取的数据 | 需要注意 |
|---|---|---|
| BioLogic | 已验证 EC-Lab MPR 布局、MPT 及成对校验 | 原文件不一定记录型号。遇到未知列宽或模块版本先导出 MPT |
| Princeton Applied Research | VersaStudio PAR 的仪器头、Segment、带单位的可用时域记录、频点。支持校准后的逐点表 | 原始 PAR 阻抗只作清点。请从 Graph View 复制校准值，保留头部和单位，在对话中确认来源 |
| Gamry | EXPLAIN DTA 的 ZCURVE 或列定义相同的 CURVE 表，及逐点表 | 实验中止标志会暂停拟合。单个文件含多套控制方法时分别导出 |
| Metrohm Autolab | 带 Autolab、NOVA 版本或 PGSTAT 仪器头的表格，已验证布局的 Z60W 复阻抗 | 仅有 Z60W 表头时保留未知厂商。NOX、OCW 后缀仅作候选 |
| CH Instruments 辰华 | 有 CHI 仪器头及单位的文本或表格 | BIN 后缀仅作候选。CV 时域分析需要记录时间 |
| Zahner | 指定 ISM 大端布局的频率、模值、相角和有效性标记，或导出表 | ISM 相角按弧度读取。未验证布局请改用导出表，ISW 只提示候选 |
| Neware 新威 | BTS 中英文逐点 CSV、TSV、TXT 或单通道 XLSX | 支持部分 NDA/NDAX 签名识别，需从 BTS 导出逐点数据才能积分 |
| LAND 蓝电 | 含蓝电、LAND 或已知型号标记的逐点表 | CLD、CEX 仅提示候选，请另存逐点表 |

原始 PAR 阻抗的限制依据 [VersaStudio 手册附录 3，第 131 页](https://www.ameteksi.jp/-/media/ameteksi/download_links/documentations/supportcenter/princetonappliedresearch/productmanuals/versastudio-manual.pdf?revision=0988628f-b3bd-4748-bfad-b3df1d5e4482#page=131)。识别为 Princeton 的阻抗导出表需由用户明确确认校准后继续。表头若已丢失，程序可能无法判明来源，务必在对话中说明仪器并保留出处。校准确认只记录用户陈述。原始 PAR、注明未校准的导出表、实验中止的 DTA 即使手动指定电路也不能定量。

### 导出列示例

- 阻抗可用 `Frequency (Hz),Zre (ohms),Zim (ohms)` 或 `Frequency (Hz);Z' (Ω);-Z'' (Ω)`。只在标题明确标负号时反号。模值与相角也须有单位。内部采用 Hz 和 Ω。
- CV 可用 `Time/s,Potential/V,Current/A`，另起首行标注技术名称。循环可用 `循环序号,工步序号,总时间(s),电流(mA),电压(V)`。总时间也可采用时分秒。纯数字须标单位，不允许用每步归零的时间代替总时间。若导出的是无符号电流，先核实并导出带符号的记录。
- 厂商信息保留在数据表前，例如 `Instrument Model: CHI660E`。Excel 需有唯一可识别的可见逐点表，支持单独的设备信息表。多通道按通道导出，公式请先转为实测值。旧版 XLS 需另存。
- 每次部署先选同一台仪器与软件版本下的已知记录，核对点数、起止时刻、首中末三点、单位、正负号、圈号、异常工步及导出设置，再与本地专家按相同筛选、权重和模型对照。公开样例通过不代表对任意格式或实际电芯的定量精度。

## 在已有 Agent 中接入

通过 [现有对话适配器](Chat_Integration.md) 的 `Conversation.scoped` 获取当前会话。后端先完成对附件的授权检查，在用户要求分析时调用以下接口。结果直接发送回对应的助手消息。

~~~python
message = thread.analyze_attachments(authorized_files)  # [(原文件名, bytes), ...]
batch_id = message["meta"]["run_id"]  # 多个独立来源时
pending = thread.tool({"action": "queue"}, reply_to=batch_id)
item = thread.tool({"action": "show", "index": 3, "quick": True}, reply_to=batch_id)
~~~

单个文件或同名配对返回 analysis。多个独立来源返回 batch，其中 `meta.items` 提供可靠的文件序号和子结果编号。一次最多显示 12 行，完整列表见附件。命令行的 `main.py batch 目录` 只处理指定目录一层内支持的文件。请先检查目录内容。

HTTP 也可用 `POST /api/v1/chat` 发送同样的工具参数。宿主把 reply_to 解析为该会话内的 run_id。批量请求可使用以下结构，示例 ID 需替换为真实的上传或存档引用。

~~~json
{
  "action": "batch",
  "items": [
    {"kind": "upload", "upload_id": "UPLOAD_ID"},
    {"kind": "archive", "cell_id": "CELL_ID", "file_id": "FILE_ID"},
    {"kind": "local", "path": "sample.csv"}
  ],
  "params": {"inspect_only": true}
}
~~~

初筛建议与人工意见分别保存在 meta.screening 和 meta.expert。grade 取 screened、review、stop、ask、inventory，批量异常另记 error。自动通过仅表示通过当前数值筛查。需要重算的清点结果可传 `{"action":"revise","run_id":"BATCH_ID","index":3,"params":{"inspect_only":false}}`。指定序号是文件选择，谱号由 spectra 或 segments 控制。

## 专家复核

对单个结果复核。用户可以在原对话要求“按复核意见重算第 3 份”，模型只读取意见和执行已核实的设置。复核写入不在模型工具列表内。两种登记方式均追加到当前隔离目录的 reviews.sqlite3，不更改源文件和旧版结果。

- 可信单人工作站可在相同 BIOLOGIC_HOME 下运行 `py -3.11 -I -B -X utf8 .opencode/skills/analyze-biologic/scripts/main.py review RUN_ID`。核对结果后输入 accept、changes 或 reject、姓名和理由，再输入 SAVE。姓名为本地自述，未进行身份认证。
- 自研页面可在原结果下挂载 [复核组件](examples/review.mjs)，样式复用 [inline.css](examples/inline.css)。只向有权限的本人提供控件。组件只向宿主发送决策、理由、revision 和 result_hash。宿主按登录身份填入 reviewer，重新检查项目、会话、角色和请求来源，再向隔离分析服务提交。浏览器和模型都不能接触服务密钥。

~~~js
import {renderAnalysis} from './inline.mjs'
import {attachReview} from './review.mjs'
renderAnalysis(element, message, resolveAuthorizedFile)
if (canReview) attachReview(element, message, submitReviewThroughHost)
~~~

后端通过 `GET /api/v1/runs/{id}/reviews` 获取状态、历史、最新 revision 和 result_hash。写入时使用同一路径的 POST 和 JSON 字段 reviewer、decision、reason、revision、result_hash。两者都需原服务 Bearer 凭据，写入另需 X-Review-Key，与环境中不少于 24 字符的独立 BIOLOGIC_REVIEW_KEY 一致，不能复用 BIOLOGIC_API_KEY。无设置默认关闭 HTTP 复核写入。请只在可信服务进程中持有密钥，使用进程和文件权限隔离模型执行环境。不要把数据库文件交给模型。

复核绑定结果摘要和来源摘要。并发版本冲突需刷新，结果文件变化后状态标为 stale。要求重算、否决或结果已变化时阻止创建与提交入库申请。认可仅适用于当前结果，不能替代入库审批。原始记录受限、待确认或仅清点时也不允许认可。此日志供工作复核，无法抵御拥有本机文件修改权限的人。
