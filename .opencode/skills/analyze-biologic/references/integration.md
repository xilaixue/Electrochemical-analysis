# 把 BioLogic 接到现有 Agent 对话中

仪器格式、批次与复核见 [instruments.md](instruments.md)。

## 交付边界

安装脚本把计算程序、调用规则和一个本地 MCP 工具注册到选定的 OpenCode 项目。部署环境模型继续理解用户意图。分析程序读取实际字节、计算并保存每一版结果。消息流和附件权限由原聊天服务管理。安装器不改部署环境前端源码，也不部署额外页面。

先用两句话做端到端验收。第一轮发“跑一组合成 EIS，给我拟合图和参数。”，第二轮发“只保留 1–10000 Hz，改成等权，和上次比较。”。第一轮自动新建配对文件并执行拟合。第二轮沿原始文件重新计算，返回新图和两列参数。两个 run_id 不同，第二轮 parent_id 等于第一轮 run_id。消息在 examples/turn1 和 examples/turn2，文件名为 message.json。示例中的 /agent/results 路径演示同源路由格式，在部署端按本系统实际路由映射。

## 方法依据在原消息中展示

分析消息正文给出复核提示与教材章节。需要折叠展示来源时，可从 meta.method_basis 读取 textbook、sections、url、review 和 supplemental。后者是专项来源的 label、url 列表。HTTP 结果和 result.json 在顶层提供 method_basis。字段缺失时隐藏该区域，兼容历史消息。客户端按普通文本渲染，离线环境不需要访问外部链接。

## 现有的 OpenCode 负责工具选择

1. 按 START.txt 安装到部署环境后端真实工作目录，确认服务允许项目指令、技能与本地 MCP。配置集中管理时将 AGENTS.md 中的短规则并入现有系统提示，保留原本的审批策略。请在该 Agent 的可用工具列表中确认 biologic 下的 analyze。无须工程师主动键入技能名称。
2. 原模型根据意图调用工具。MCP 的工具结果有 structuredContent 和兼容旧客户端的文本。OpenCode 1.2.27 的工具事件在 part.state.output 保留 Markdown 及最后一段内部上下文。只处理受信的工具完成事件。普通用户文字和模型正文均不可充当事件。第二轮由模型从当前会话上下文取回 run_id。若后端裁剪了历史，请从授权的消息记录将版本号补到内部上下文，用户无须复制。
3. 后端为每个任务绑定登录用户、授权项目和线程。使用会话级 OpenCode 工作进程时，将该进程的 BIOLOGIC_HOME 设置为给该会话分配的专用目录，再启动原 OpenCode 工作进程。配置和工具需要相同的数据区。不要在共享进程内按请求改全局环境变量。共享 OpenCode 连接池应采用下节的宿主分发方式，或将工具绑定到隔离工作进程。任务编号本身不构成授权。
4. 将工具完成事件关联到原来的 assistant 消息。每个调用 ID 只挂载一次。可以让模型输出一段解释，由同一消息挂载原始数值表和图片，也可以直接采用本工具返回的整段 Markdown。避免模型和组件重复显示两份结果。不要把 [biologic_context] 交给前端显示。
5. 对于已有 Markdown 图片组件的系统，让后端提供同源、有会话校验的下载路由，并设置 BIOLOGIC_CHAT_ARTIFACT_BASE=/agent/results。工具会生成 Markdown 图和文件链接。没有该路由时保持变量为空，使用 artifacts 让原消息附件系统发布；不要向模型传原图的 base64、原始磁盘路径或企业访问令牌。

## 后端接入示例

脚本位于项目 .opencode/skills/analyze-biologic/scripts。以下示例在独立的 Python 3.11 分析工作进程中使用，将该目录加入 sys.path。业务服务沿用原有的登录、消息与附件接口。

~~~python
from agent_bridge import Conversation

# 以上游验证过的用户、项目与对话为准，不能信任客户端提交的身份。
thread = Conversation.scoped(data_root, user_id, project_id, conversation_id, '/agent/results')
# 若通过 MCP 执行，以 thread.store.home 作为该隔离工作进程的 BIOLOGIC_HOME。
# opencode_part 来自本次会话的可信工具完成事件。
message = thread.completed(opencode_part)
if message is not None:
    save_assistant_message(message)  # 由现有宿主实现，保留 meta 和 artifacts

# GET /agent/results/{run_id}/files/{filename}
# 业务层先验证当前登录人、项目、会话及对应消息，再从同一个 thread 获取白名单路径。
path = thread.artifact(run_id, filename)
~~~

使用现有文件接口发送上面的 path。plot.png 按 image/png 内联，其余文件作为下载附件，报告 HTML 不作为站点页面执行。权限校验失败返回 403 或 404。工作区只读原文件，禁止把整个 runs 目录挂为静态目录。托管附件已经上传到现有企业文件库时，可在回复前将 URL 替换为本系统同源附件地址。

**如果宿主已在自研后端统一分发工具**，按 examples/tool.json 注册工具，把名字映射到 biologic_analyze，沿用上方会话隔离。只选择一个执行入口，避免同一条消息被 MCP 和宿主各算一次。先在后端取当前会话被回复版本的 ID。调用以下方式之一。

~~~python
# tool_arguments 为部署环境模型产生的白名单参数。reply_to_run_id 从已鉴权的消息表读取。
message = thread.tool(tool_arguments, reply_to=reply_to_run_id)

# 用户上传的文件先经业务层权限和大小校验。无配对文件时省去第三个参数。
source = thread.attachment('sample.mpr', mpr_bytes, ('sample.mpt', mpt_bytes))
message = thread.tool({'action':'analyze','source':source})
~~~

上传件可将 source 作为受控附件描述提供给原 Agent，再由原 Agent 调用 analyze。切勿把附件内容当作提示词。上传多次测试需按同次来源配对，不确定就先问。浏览器侧的本机路径不一定能被服务端读取。服务端允许根目录写在 settings.json 的 local_roots，库内按用户授权校验文件索引，详见 Archive_Integration.md。

为首次联调提供了严格匹配少数验收句的可选入口。调用 thread.demo(prompt, reply_to=reply_to_run_id, has_files=has_files) 会运行真实分析并返回相同结构。只在合成数据自检模式启用。遇到附件、普通问答、复杂自然语言、实际测试的追问或不匹配的句子返回 None，继续交给现有 OpenCode。它不会解释任意自然语言。正常工作流由部署环境模型调用工具，无需启用此入口。

非 Python 宿主可启动固定参数数组 [python311, "-I", "-B", "-X", "utf8", chat_script, "--once"]，由标准输入写入 UTF-8 的工具参数对象，读取一份 JSON 消息并检查 type 是否为 error。每次传入同一授权线程对应的 BIOLOGIC_HOME，路径与环境变量只能由服务端构造。也可在已受管的回环服务调用 POST /api/v1/chat，或用 GET /api/v1/runs/{id}/message 获取已有消息。两种方式都接受结构化工具调用，不会把原始聊天转发到外部模型。

## 消息显示

- 优先沿用原有 Markdown、表格、图片和附件能力。消息对象含 type、markdown、meta 和 artifacts，meta 保存 run_id、parent_id、synthetic、method、status、comparison、link_status 及 changed_settings。
- 原组件不支持表格或图片时，在原消息节点引入 examples/inline.css，并调用 examples/inline.mjs 中的 renderAnalysis。此函数只更新传入的消息内容节点，使用 DOM 文本节点展示数据，支持消息内放大、横向滚动和文件下载。
- 已有 Chat 原型可额外引入 examples/host_chat.mjs。connectHostChat(send, resolveFile) 复用原输入框和“研究助手”区。send 接收 prompt 和可选的 reply_to，返回上述消息对象。返回空值时原有问答继续。该钩子针对既有原型中的 analyze、state、render 等函数，正式前端使用自己的消息组件生命周期。
- 对于 unmatched 情况，实际枚举值为 missing。将 meta.fields 映射到同一消息下的补录控件。没有表单组件时也可以逐项对话采集，用户要求暂存后调用 draft。不得将普通“确认”“继续”或模型输出映射成正式写库。查询错误和重复候选应先核实，合成任务没有补录或审批动作。

~~~javascript
import { renderAnalysis } from './inline.mjs'
renderAnalysis(assistantMessageBody, message,
  (id,name) => '/agent/results/' + encodeURIComponent(id) + '/files/' + encodeURIComponent(name))
~~~

## 内网检查

| 场景 | 应出现的行为 |
|---|---|
| 两轮 EIS 示例 | 同一对话两版结果，首轮 67 点，第二轮 38 点，xlsx 可下载，Archive 请求数为零 |
| “什么是 EIS”或“不要运行，只解释” | 普通问答，不触发拟合 |
| “跑一组合成 GITT / PITT”分别运行 | 提示波形候选、缺少哪些假设，默认不报 D |
| 给实测文件，不给方法 | 自动识别。对照失败时停止拟合，保留差异说明 |
| 新线程仅说“改成等权” | 要求明确对象，不跨会话取上次结果 |
| “去掉低频”但未给界线 | 询问频率下限，不擅自剔点 |
| 新文件和旧追问同轮出现 | 先明确操作对象，不继承其他样品的体系 |
| 未匹配、查询失败、多人并发 | 待补录与连接错误分开处理，跨用户或跨会话不可读写 |

## 参考

- [OpenCode 技能](https://opencode.ai/docs/skills/)
- [项目常驻指令](https://opencode.ai/docs/instructions/)
- [OpenCode MCP 配置](https://opencode.ai/docs/mcp-servers/)
- [MCP 工具结果](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)

# BioLogic 对话工具与 Archive 对接

## 默认部署

本包运行在本地部署环境的 OpenCode 工作目录。安装与自动调用见 START.txt 和 Chat_Integration.md。合成自检只需在当前对话发起，无需启动下述 HTTP 服务。MCP 与宿主桥接只开放演示、分析、复算、查询、回看、草稿和参数说明。正式提交由授权人员在审批流程完成。

- 单机默认工作区为 %LOCALAPPDATA%/BioLogicLab。宿主系统由登录人、授权项目、会话分配专用 BIOLOGIC_HOME，按工作区放入经批准的 settings.json。配置文件仅存网关、参数映射及令牌环境变量名。必须由宿主隔离目录访问与企业鉴权，尤其不要让一个共享服务以同一身份替所有用户查库。
- 上传件保存在 uploads，结果保存在 runs，草稿保存在 drafts，inbox 为允许输入目录。配置 local_roots 只增加经审批的服务端目录。按内网生命周期策略清理，避免早于复算、签核和审计。浏览器用户设备的路径无法自动映射到服务器。
- 使用已有企业 API 时，可选择以独立受管工作进程运行 scripts/main.py serve --port 8791，只提供回环接口，须由后端注入 BIOLOGIC_API_KEY。该进程没有首页，不提供前端应用。使用当前环境的 Python 3.11 解释器，参数加 -I -B -X utf8。只允许后端设置 Authorization Bearer 和本机 Host，不向浏览器下发密钥。网络层由宿主后端实现鉴权、同源校验、限流、审计和审批。
- 对话工具使用只读身份。不要把具有写权限的 HTTP 实例暴露给模型或其命令执行环境。审批实例与分析实例单独部署，审批凭据和一次性确认值只能在审批后端处理。单次提交需复核草稿、列出的身份和项目，记录企业回执。单机测试队列不提供断电恢复或跨进程锁。生产审批须由企业后端按幂等键强制唯一和原子性。
- 附件只向原消息发布白名单内文件。正式访问时校验用户对本次会话及结果仍有权限。接口仅接受固定地址的内网适配器，不允许模型或浏览器传入任意下载 URL。

## 分析服务 HTTP 接口

除上传原始字节外均用 application/json。所有路径相对 /api/v1/。机器可读契约见压缩包 openapi.json。POST runs 与 revise 返回 HTTP 202，轮询 GET runs/{id}。queued、running、done、failed 是任务状态。done 后再看 result.status 的 ready、review、blocked。400 为参数错误，401/403 为身份或来源错误，404 为文件或记录缺失，502 为适配器错误。失败响应包含 error，勿将异常当成空查询。单文件上限默认 128 MiB，可调 max_MB。

| 方法与路径 | 输入或动作 | 输出 |
|---|---|---|
| POST chat | examples/tool.json 的 inputSchema 对应对象 | 同步返回一条消息，含 markdown、meta、artifacts，禁止 commit |
| GET runs/{id}/message | 读取已有版本 | 同上，无重复计算 |
| GET meta | 参数、服务状态 | options、defaults、archive、write、prompt |
| POST uploads?name=文件名 | 文件名用 URL 编码，body 传单个文件字节 | 201 与 upload_id |
| GET files?cell_id=编号 | 查经过授权的电芯文件索引 | files 数组，含 cell_id、file_id、name |
| POST runs | 见下方三类来源 | 202 与 run_id |
| GET runs/{id} | 每 1–3 秒查询 | state，完成后含 result |
| GET runs/{id}/files/{name} | 仅列出的文件 | result.json、analysis.xlsx、plot.png、series.csv、report.html。对照失败不生成图片 |
| POST runs/{id}/suggest | prompt 字符串 | patch、mode、review，只建议不运行 |
| POST runs/{id}/revise | patch 与 note，可选 cell_id | 202，生成新的 run_id。传空 patch 和 cell_id 可重新查询 |
| POST runs/{id}/drafts | values 字段对象 | 201，draft_id、state、summary、counts、can_write，允许写入时另有 approval_nonce |
| POST drafts/{id}/commit | 仅人工审批后端使用，含 reviewed 真值、一次性 approval_nonce、confirmation | 成功须有 committed 和 receipt。提交结果不确定时禁止自动重试 |

上传场景连续两次调用 uploads 分别得到主文件和对照编号。以下每一行都是独立的 POST runs 请求体。有效电芯编号可选。使用数据库来源时必须先选中唯一文件。

```json
{"source":{"kind":"upload","upload_id":"主文件编号","reference_upload_id":"对照编号"},"settings":{"system":"full_cell"}}
{"source":{"kind":"local","path":"D:\\ApprovedData\\CELL-0001_PEIS.mpr","reference":"D:\\ApprovedData\\CELL-0001_PEIS.mpt"},"cell_id":"CELL-0001","settings":{"channel":"we","model":"auto"}}
{"source":{"kind":"archive","cell_id":"CELL-0001","file_id":"FILE-001"},"settings":{"method":"auto"}}
```

用 POST runs/{id}/revise 修改参数。方法变化后清理不适用的旧分段设置。指定 segments 只更改所选段的配置，重新从源文件计算和导出整版。若只希望分析指定频谱，用 spectra 数组。源文件摘要变化会阻止复用版本。原始数据行从 1 起，rows 包含两个端点。编号以本次所选区间内分段为准。

```json
{"patch":{"segments":{"3":{"gitt_window_s":[10,60]}},"plot_segment":3},"note":"第 3 段取 10 至 60 秒"}
{"patch":{"model":"R0-RQ","weight":"uniform","fmin_Hz":1,"fmax_Hz":10000},"note":"等权重算"}
{"patch":{"segments":{},"oxidation_V":[3.3,3.8],"baseline":"linear"},"note":"限定氧化峰"}
```

result.classification 给出 instrument、detected、method、confidence、candidates 和 evidence。result.comparison 给出同次导出的核查覆盖。result.tables 包括 eis、parameters、circuits、impedance、pulses、pitt、fit_points、branches、peaks、pairs、steps、tafel 中适用的表。接口摘要按表取前 60 条，并可追加选中段，逐点表只进完整 JSON。表格实际总行数见 table_counts。changes 最多 100 条，只比较同方法、同行范围和可对齐记录。impedance.used 标明真实参与拟合的行，窗口外的复数预测和 KK 分量均为空。不同频率集合或权重的 AICc 不可直接比较。series.csv 为标准化后的关键序列。

## 后端命名字典与 Archive

settings.example.json 的路径留空。先让服务端将字典、查询、文件和写入路由映射到以下契约。支持同一受信任 HTTPS 网关和可选内部 CA。沿用 base_url、auth、scope、cells.map、rows、total 的配置思路。params 映射内部参数名到实际接口名。点路径从响应根开始，列表 map 从单条记录开始。读取只用已授权的项目范围，默认 GET，可配置 method 为 POST 并显式声明 read_only_post。服务有业务状态码时配置 success_path 和 success_value。请为适配器单独配置最小权限身份。

| 配置项 | 请求 | 约定返回与校验 |
|---|---|---|
| dictionary | scope | data 有 version、rules、aliases、fields，格式见 dictionary.example.json。服务端可将既有数据字典转为此结构 |
| cells | scope、id | data.list 和 data.total。按项目精确查询，map.id 必须是字符串，保留前导零。只映射获准展示的电芯字段 |
| files | scope、id | 文件行映射为 cell_id、file_id、name、path、sha256。path 与 sha256 可空。总数与结果不符停止 |
| download | scope、id、file_id | 按支持的原始或导出格式返回原文件字节，由内网后端解析 OBS 对象并代取，令牌不转发给其他域 |
| prompt | scope、prompt、method、settings、allowed、run_id | 可选 POST，现有 OpenCode 适配器仅返回 data.patch。不得把未授权数据发给外部模型 |
| commit | scope、record 与 Idempotency-Key | 人工确认后的 POST，返回 data.receipt 与 data.cell_id。接收方须按幂等键去重 |

- 字典先从文件主名读取命名规则。后端仅发布已审核的正则，用命名组 id 取别名。按 aliases 映射成主键，支持一对多。没有提取结果时仅以完整主名做精确查询。规范化限 NFKC 和首尾空格。不要随意去掉连字符、前导零、极性、平行样或通道位。编号重复、近似匹配或文件索引冲突时不自动绑定。手动指定编号后再次查询。匹配到的设计和工况只作为上下文，不能直接替代扩散模型参数。
- Archive 挂测表可保留原字段名称和必填逻辑，网关将可补录字段转换为 fields 数组，key 使用字母开头的英文标识，支持 label、required 和 options。cell_id 是必需的唯一主键。页面只采集字典声明的字段，已匹配电芯不修改主表。数据库再次校验权限、必填字段、取值域及唯一性。
- 第一步配置 base_url、scope、dictionary、cells、files、download、local_roots 与 nas_roots。示例只接收服务端本机绝对目录或允许的共享路径。支持 bearer 或 X- 前缀的 header。凭据使用受控环境变量。确认后设置 mapping_confirmed 为 true，保持 enable_write 为 false。关联逻辑会区分未配置、不可用、未匹配、歧义、冲突、已匹配。
- 原文件经上传或本机分析后，草稿只包含原文件名、SHA256、来源文件 ID（若有）、电芯元数据、版本设置和结果摘要。它不会自动把原文件复制到 NAS/OBS。需要持久归档时，业务后端先将文件存入受管对象存储并按 SHA256 关联，在审批服务校验可追溯的文件 ID。
- 写入前需完成测试环境联调。企业端支持 record.action 的 add_result 或 register_and_add_result，后者需保证补录及结果写入的原子性和防重。真实提交必须单独配置 commit 与 write_auth，审批端开启 enable_write。用户核对草稿、原结果和质量状态，再手动键入“确认入库 电芯编号”。接口再次查询字典版本和唯一性。草稿不等于入库，回执缺失即 uncertain，使用幂等键从宿主系统核实，勿重复提交。模型无权替人批准。
- 只有可选的 suggest 接口使用以下规则。未配置 prompt 路由时仅支持有限语法。输入“用 R0-RQ 在 1 到 10000 Hz 等权拟合”“第 2 段改用 10 到 60 秒拟合”“氧化峰 3.3 到 3.8 V，线性基线”。核对建议后执行。任意自然语言由现有 OpenCode 会话加载技能或由同网关 prompt 适配器处理，不需新模型服务。适配器必须只返回允许字段的 JSON，不可执行模型提供的命令。物理长度、体系和确认项须由人核实。

## 上线前验证

1. 在本机运行 install.cmd 及 verify_api.cmd。后者只在临时目录模拟网关，自动测试使用纯合成样本，不连生产库。
2. 每台设备、软件大版本和主要技术各选一份允许内部使用的 MPR 与同次全量 MPT。先核对时间、Ewe、电流、频率、虚部、Ns、点数和工步。查看 comparison.fields 的 rtol、atol、missing、first_bad_row。未知列保留原件，再导出 MPT 处理。
3. 与工程师已认可的方法对齐电路拓扑、型号、频率范围、权重、背景、扩散几何、扫向和峰窗。同次导出数值一致仅证明读取链路。方法验收还需逐段与参考值对比。
4. 至少跑通唯一编号、同名多条、无记录、接口断连、已失效路径、错误符号、权限拒绝、重拟合及回执不明等情形。在测试库核验写入一次且只有一次，旧结果可追溯。当前交付未访问企业系统。
