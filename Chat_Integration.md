# 把 BioLogic 接到现有 Agent 对话中

1.6 合并了批量筛查与多仪器识别。多附件、批次回看、单文件重算和人工复核的接入方法见 [Instruments.md](Instruments.md)。在现有消息组件下按权限挂载 [review.mjs](examples/review.mjs)。无需单独页面。

多文件来源、材料参数范围表、待补充状态与人工锁定确认见 [同芯多谱说明](Joint_EIS.md)。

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

## v1.4 对话结果

- 现有服务继续用 POST /api/v1/chat 或 MCP analyze，工具定义与 openapi.json 和 examples/tool.json 同步。直接调用进程用 chat.py --once，单个 UTF-8 JSON 对象从标准输入传入。Codex 项目入口见 [.agents](.agents/skills/electrochemistry/SKILL.md)。OpenCode 可用 [/electrochem](.opencode/commands/electrochem.md)。
- “跑一组合成有限扩散 GITT”映射为 `{"action":"demo","sample":"GITT_FINITE"}`。继承上次返回的 meta.run_id，用 `{"action":"revise","run_id":"<上一条 ID>","params":{"diffusion_model":"analytic"}}` 检验强制短时公式会拒报。循环演示传 CYCLING。
- 在当前气泡显示 markdown、图片和附件。读取 meta.decisions 的 target、route、verdict、evidence、limits、next_experiment。该摘要最多 32 行，完整结果用 result.json。存在 needs_input 时等用户回复。不得把 review、withheld 或空值渲染成通过或零。
- 结果中的 drt、ica、semi_integral 和逐点曲线仅在完整导出中获取。不要将这些数组回填到聊天上下文或草稿。对话历史只需保留 run_id、版本关系与必要的结果摘要。
