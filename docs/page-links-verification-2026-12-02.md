# 页面内容关联回答验证（2026-12-02）

契约见[搭建文档](../考研Agent平台搭建文档.md#页面内容关联回答契约2026-12-02)。代码在 `feat/data-corpus-cleanup` 分支实现，由 Codex 按端拆成三份委托契约并行完成，当前会话验收。验证只在本机进行，日常服务、真实模型和公网都没有运行。

## 用户决定

- 考情：由代码直接回答，并附真题分析页入口，不回到知识检索。
- 题库：题干（不含答案）进入检索，单独建一个领域。
- 页面链接只在聊天和历史中显示，不进入导出。
- 上一轮改动先提交（`ccfeea8`），本轮再实施。

## 实现摘要

- **Python**
  - `retrieval.py` 支持 `domain=question` 题干领域：字段白名单，答案、解析等字段一律拒绝；索引独立。
  - 知识专家在原检索之后取至多 2 道相关题目，作为独立数据段放进模型输入。模型正文出现作答表述时，丢弃模型文本，改用规则结果。这部分逻辑在 `contains_question_answer`。
  - 考情问题在 `resolver.py` 的联网补查判断之前做本地判定，复用 `exam_priority.py` 生成回答。
  - MCP 工具新增可选参数 `domain`，契约已补充说明。
- **题干语料**：`scripts/build-question-stem-corpus.py` 只读导出题目，SQL 只列出白名单字段，不含 `answer` 和 `analysis`。
- **Java**
  - `ResultResourceLinks` 生成 `resourceLinks`：资料按标题＋URL、题目按审核状态＋启用状态＋版本、院校按校名，都要精确匹配。
  - 主对话和同步任务两条路径共用这套逻辑。上游返回的同名字段在 `AgentResponse.setResult` 中丢弃；链接查询放在写事务之前。
  - 导航随链接类型追加对应入口。导出不包含 `resourceLinks` 和 `relatedQuestions`。
- **前端**：`TaskResultView` 在正文下方渲染链接组，推荐卡片显示“院校详情”，`resourceRoute` 增加院校路由。

## 语料与索引

- 新语料为 `.cache/page-links-20261202/question-stem-corpus-c554242be7af818e.json`，releaseId 为 `rag-v1-c554242be7af818e`，共 2962 条，在上一版 2006 条的基础上追加了 956 条题干。
- 向量索引在 `.cache/page-links-20261202/index`，共 2182 个资料块，模型为 `BAAI/bge-small-zh-v1.5`。
- 本机 `.env` 仍指向上一版 `rag-v1-6d48abc9af68cd0b`，尚未切换。

## 测试

| 范围 | 命令 | 结果 |
| --- | --- | --- |
| Python 全量 | `cd kaoyan-agent && ../.cache/mcp-pdf-venv/bin/python -m pytest -q` | 1238 项通过，其中新增 `test_page_links.py` 39 项 |
| 脚本 | `.cache/mcp-pdf-venv/bin/python -m pytest -q scripts/tests` | 149 项通过，另有 7 个子测试通过 |
| Java | `bash mvnw -B -ntp verify`，JDK 25，编译目标 17 | 283 项中 281 项通过，2 项既有 Redis 导出测试跳过 |
| 前端 | `npm run build` | 通过，仍有包体超过 500 kB 的提示 |
| 前端页面 | Playwright 模拟 API，Codex 执行 | 桌面与移动宽度共 28 项通过（当前会话未重跑） |

**真实语料抽查**：关闭模型，使用 hybrid 检索和新索引，调用同步问答接口。

- “TCP三次握手的过程”“大模型的基本原理是什么”：引用的资料和上一版相同，概念排序没有受到题干影响。TCP 一题附了 2 道相关题目。
- “排序这一章在408真题里考频高吗？”：由代码直接回答“考察了 18 年，累计 102 分，高频必考：是”，并带第三方口径说明；没有引用，也没有调用模型。
- “我的错题里排序考频高吗？”：涉及个人学情，没有走考情直答。
- “什么是死锁？”：知识资料没有覆盖，返回“资料不足”，同时附 2 道死锁相关题目。死锁讲义（document 29）许可待核实，不在知识库中。

## 已知限制与未运行

- 作答拦截只识别明确的作答表述，换一种说法暗示答案的情况拦不住。
- 上游伪造的 `resourceLinks` 会在 `AgentResponse` 中丢弃，但目前只有导航测试间接覆盖这一点，没有专门的集成测试。
- 前端相关题目的标题保留了原题中的全角空格占位。
- 未运行：真实 DeepSeek（包括作答拦截在真实模型输出下的效果）、日常 MySQL 三端联调、浏览器登录态检查、MCP 模式下的真实子进程检索，以及日常服务切换和部署。

## 20 篇讲义主题重写入库（2026-12-02）

- **原始来源许可核实**：document 25–44 的来源都是商业教材，不能作为知识库来源。
  - SRC-OS-001《计算机操作系统（第4版）》：授权状态仍为 PENDING。
  - SRC-DJW-007《数据结构（C语言版）第3版》：资料是高校网站上的样章 PDF，“ALLOWED”只限于整理参考。
  - SRC-DJW-008（智慧教育平台课程）：同样仅限知识点核对。
  - 讲义只作选题清单，不复制原文，也不以这几份材料为来源。
- **重新撰写的草稿**：由 Codex 依据白名单内的原文撰写，共 45 篇（操作系统 27、数据结构 18）。来源为 OSTEP 26 篇、hello-algo 12 篇、MIT OCW 7 篇，审阅稿见 `outputs/knowledge-lectures-20261202/review.md`。用户 2026-12-02 全部批准，批准版为 `kaoyan-agent/knowledge/reviewed-knowledge-lectures-20261202.json`，相对草稿只改了审核状态。
- **语料**：在 `rag-v1-6d48abc9af68cd0b` 上用 `--concepts` 并入这 45 篇，再追加 956 条题干，得到 `.cache/lectures-20261202/question-stem-corpus-6804a3c8151dd93f.json`。releaseId 为 `rag-v1-6804a3c8151dd93f`，共 3007 条，其中知识 85 篇。向量索引在 `.cache/lectures-20261202/index`，共 2227 个资料块。
- **检索回归**：讲义主题 25 题、上一批 11 题，在 lexical、bm25、hybrid 三种后端下全部通过。其中 6 道讲义题在首轮因问句带逗号被分段、主题词丢失而未命中，改成单句问法后通过；原问法的检索缺口仍然存在，属于检索代码问题。
- **实测**（关闭模型，hybrid）：
  - “什么是死锁？”命中 `lecture-os-deadlock-conditions`，并附 2 道相关题目。
  - “页面置换中的Belady异常是什么”命中 `lecture-os-fifo-belady`。
  - “银行家算法怎么判断安全状态？”只命中“死锁避免”一篇，安全序列的计算步骤仍然缺资料。
- **学习资料页**：依次做只读预览、隔离库预演（插入 45 篇、重复导入不改变数据），再写入日常库。清单 SHA-256 为 `f29854928dd3ffb22a8b780e134b0135051fa2e77696c0d50706461be79b9851`。`document` 表从 57 篇增加到 102 篇，原来那 20 篇讲义保留不动。
- **剩余缺口**：银行家算法的计算步骤、广义表、线索二叉树、十字链表、AOE 关键路径还没有找到白名单内的合适原文。Prim 和 Floyd 已取得原文，但受本批 45 篇上限限制，留到后续。
- **测试**：`scripts/tests` 共 154 项通过，另有 7 个子测试通过。
- **切换**：经用户确认，本机 `.env` 已切换到 `rag-v1-6804a3c8151dd93f` 及其索引，`RAG_BACKEND=hybrid` 不变。按 `.env` 加载核对：共 3007 条，其中院校 1966、题干 956、知识 85。切换前的配置保存在 `.cache/lectures-20261202/env-rag-before.txt`。切换时 Agent 没有运行，下次启动生效。

## 联网补查词表与资料页链接修复（2026-12-02）

- **问题**：robin 账号问“银行家算法怎么判断安全状态？”时提示“本轮未匹配公开补查范围”；所有知识回答都没有资料页链接。
- **根因 1**：联网补查的公开词表只有考情关键词、章节名和 13 个固定主题，共 241 项，不含“银行家算法”；问法也只接受“X是什么／讲解X”。
- **修复 1**：由 Codex 实现，契约见搭建文档 11-20 节的“2026-12-02 补充”。
  - 词表并入当前语料的题库知识点和知识资料关键词，经过过滤，并按语料版本隔离。
  - 新增“X怎么／如何〈动词〉Y”“X中的Y是什么”两种问法。
  - 外发仍只用模板和标准名称。
  - 未匹配时的提示改为建议用单一知识点问法。
  - `public_questions.py` 把“怎样”算作提问词。
- **根因 2**：Python 给知识引用标题加了“【来源 · 已核对出处】”前缀，Java 按标题精确匹配资料页时对不上。
- **修复 2**：`ResultResourceLinks` 只去掉这种固定格式的前缀后再匹配；新增回归测试，修复前失败。
- **测试**：

  | 范围 | 结果 |
  | --- | --- |
  | Python 全量 | 1266 项通过 |
  | `scripts/tests` | 154 项通过，另有 7 个子测试通过 |
  | Java `verify` | 284 项中 282 项通过，2 项 Redis 导出测试按原样跳过 |

- **本机语料只读核对**：词表从 241 项增加到 721 项。
  - “银行家算法怎么判断安全状态？”转成“请讲解：银行家算法；安全状态。”
  - “银行家算法如何避免死锁”转成“请讲解：银行家算法；死锁。”
  - 带错题或“我的进度”的问句被拒绝。
  - “页面置换算法有哪些”仍被拒绝，因为语料只登记了“页面置换”。
- **已知限制与 2026-12-04 回归**：语料新增词仍按规则过滤。纯 ASCII 字母数字词去空格后至少 3 字符才收录，其他不超过 2 字符的新增词仅能用于契约列出的两项问法。内置词表沿用原规则。本机 `rag-v1-6804a3c8151dd93f` 只读核对得到 716 个词条，语料新增的 52 个短词仅用于两项问法。“运行是什么”“偏移是什么”“DF是什么”均拒绝补查；“进程状态中的运行是什么？”及“银行家算法怎么判断安全状态？”仍可生成固定模板请求。
  - 修复前，同步、单项 SSE、复合 SSE 的 3 项 Dijkstra 回归及短词规则的 10 项断言失败；修复后相关回归通过，3 个入口都命中同一篇讲义。HTTP 替身核对了外发前的公开子问题和最终请求正文，含隐私分句的请求只投影公开子问题，`NO_WEB` 用例无网页搜索请求。
  - 本轮 Python 全量 1,290 项通过。`scripts/tests` 共 154 项通过，另有 7 个子测试通过。
  - 讲义评测在 BM25 和 lexical 各 30/30 通过，包含 5 个新增逗号用例。首轮用不带科目名的“多级反馈队列，为什么要定期提升低优先级作业？”时，两种后端都误引图遍历。当前科目规则把“队列”识别为数据结构，新增用例因此明确写作“操作系统的多级反馈队列”。
- **2026-12-02 运行状态**：当时三端已按该版代码重启。真实 DeepSeek 联网补查和浏览器登录态实测未运行。

## 跨科目提示词修复（2026-12-04）

- “多级反馈队列”原先只命中“队列”，同步问答按数据结构检索并引用图遍历。补充操作系统长术语及组成原理的“数据通路”、计算机网络的“域名服务器”，沿用长词优先和多个科目提示并存时不限制科目的规则。
- 用一次性脚本只读扫描 `rag-v1-6804a3c8151dd93f` 的 85 篇知识资料、956 道题干，共 3,375 个标题、关键词和知识点字段。36 个科目不符字段中，15 个改为正确科目，13 个因保留多个科目提示而不再硬筛科目，8 个仍有歧义。原本识别正确的 1,016 个字段仍识别为相同科目。
- 剩余 8 项包括孤立的“位图”、中断及子程序压栈、3 道周期中断调度题、2 道题干明写“数据结构”的操作系统题，以及虚拟存储与指令执行交叉的一题。试加“虚拟存储管理”会改变 2 个原本正确的组成原理字段，因此沿用原规则。
- 首次补词前，新增参数化测试有 15 项失败。最终 24 项专项全部通过。两种离线讲义评测均从 30/31 变为 31/31，只有无科目名的多级反馈队列用例发生变化，引用由 `expansion-ds-graph-traversal#0` 改为 `lecture-os-mlfq#0`。将该问句的逗号去掉后单独复测，两种后端也都命中相同讲义。
- 默认 10 例 BM25 在讲义语料上修复前后都通过 3 例，逐例结果一致。另用仓库演示语料运行同一组用例，修复前后均为 10/10。Python 全量 1,314 项通过，脚本测试 154 项和 7 个子测试通过。

## 真实 DeepSeek 联网补查抽查（2026-12-04）

- **环境**：本机进程内调用 Python 同步入口 `/internal/rag/chat`，读取根 `.env`：`LLM_ENABLED`、联网补查开启，提供方为 `https://api.deepseek.com`，检索后端 hybrid，语料 `rag-v1-6804a3c8151dd93f`。日常三端、MySQL、Redis 均未运行，也未启动；没有经过 Java 和浏览器。
- **方法**：给 `core.model.project_web_question` 加进程内记录，核对实际外发的问题文本。共 5 个问句，每个只请求一次。
- **结果**：

  | 问句 | 外发联网文本 | 结果 |
  | --- | --- | --- |
  | 银行家算法怎么判断安全状态？ | 请讲解：银行家算法；安全状态。 | COMPLETED。附本地讲义与联网来源（OSTEP 中文版第 32 章），讲清了试探分配与安全序列 |
  | 我错了好几道题，什么是线索二叉树？ | 请讲解：线索二叉树。 | 私人分句没有外发。联网解答未通过核对，提示“已保留通过核对的要点”，但保留的两段只讲二叉树节点和遍历，没有回答线索二叉树 |
  | 运行是什么 | 未外发 | 符合短词规则，由本地讲义回答 |
  | 什么是十字链表？ | 未投影（词表无此词） | UNSUPPORTED，提示改用单一知识点问法 |
  | 银行家算法，怎么判断安全状态？ | 未投影 | 本地检索已命中死锁避免讲义（逗号修复生效），但 `public_subquestion` 只取逗号后的“怎么判断安全状态？”，无法匹配词表，没有联网补查安全序列 |

- **遗留**：
  - 逗号前置主题在联网投影一侧仍会丢失，问题在 `core/public_questions.py` 的 `public_subquestion`。
  - 联网核对失败后，保留的本地要点可能不针对所问知识点，结果仍标为 COMPLETED。
  - 未运行：浏览器登录态与三端联调。

## 逗号前置主题的联网拆句修复（2026-12-04）

- **问题**：上一节遗留的“银行家算法，怎么判断安全状态？”不联网补查。复查发现有两个原因：
  - `public_subquestion` 只取逗号后的“怎么判断安全状态？”。
  - 本地资料覆盖一部分时，模型标出的缺口片段（本次真实输出为“怎么判断安全状态”）会替换原有补查范围；这个片段没有主题，投影失败，补查被取消。第二个原因不依赖逗号。
- **契约**：见搭建文档 11-20 节“2026-12-02 补充”末尾的 2026-12-04 补充。
- **修复**：
  - `core/public_questions.py`：首个公开知识分句以“怎么／如何／怎样”开头，且前面紧挨着一个只用逗号隔开、只是知识点名的短句时，两句合并。知识点名不得含提问词、私人信息、考情或招生事实、年份及代码。
  - `agents/knowledge.py`：缺口片段只有能够投影时才缩小补查范围，否则沿用本轮公开分句。
- **测试**：
  - 新增拆句正反例 7 项、投影 2 项、应用外发 1 项（逗号版），共 10 项，修复前其中 5 项失败。
  - 缺口收窄新增“适用条件是什么？”用例，修复前联网请求数为 1，期望 2。
  - Python 全量 1,325 项通过，`scripts/tests` 154 项通过，另有 7 个子测试通过。
- **本机语料投影核对**（只读）：

  | 问句 | 外发文本 |
  | --- | --- |
  | 银行家算法，怎么判断安全状态？ | `请讲解：银行家算法；安全状态。` |
  | 运行，怎么判断阻塞？ | `请讲解：运行；阻塞。` |
  | 我错了好几道题，怎么判断安全状态？ | 不合并，不外发 |
  | Dijkstra 算法，为什么要求边权非负？ | 不合并，不外发 |
  | 页面置换，如何选择淘汰页？ | 合并为“页面置换如何选择淘汰页”，但“淘汰页”未登记，不外发 |

- **真实 DeepSeek 复测**（环境同上一节，1 个问句）：“银行家算法，怎么判断安全状态？”外发 `请讲解：银行家算法；安全状态。`，结果为 COMPLETED。答案附本地讲义和联网来源，讲清了安全序列与拒绝不安全分配。联网来源是 learn.microsoft.com 上的归档博客，来源标签显示为“微软官方文档”，标签口径待核对。
- **未运行**：浏览器登录态与三端联调。

## 2026-12-04 发布语料联网词表与原始来源核验

契约在[知识问答联网降级](../考研Agent平台搭建文档.md#知识问答联网降级契约2026-11-20)下的“原始来源路径核验”和“发布语料词表扩展”。README 同步联网入口说明，RAG 契约明确区分题干补词与题干检索命中。

### 发布语料词表

- `core/public_search.py` 按当前 `Corpus` 懒构建并缓存。采集标题、关键词、题干知识点，以及已发布正文和题干记录内容。题干附带关键词须有题面或知识点支持。院校、归档考情和不可检索状态继续排除。内置名称优先，外发继续用固定模板。
- 正文按标点、空白及明确的连接词、虚词和泛化动词切分，再去除边缘的限定语。完整片段限 3–12 字符，须带术语式词尾或呈大写缩写形式，并由两篇不同记录支持，或者已有完全一致的结构化术语。罗马编号、选项字母串、十六进制值及数值量词样式排除。同一题的标题和正文合计一票。完整停用表见 `CORPUS_TEXT_STOPWORDS` 和 `CORPUS_UNLABELED`。“的方法”切分后只余停用词，“可以用”“之后再”作为边界，旧元数据即使有“运行”这样的两字词也只能在约定两项问法中使用。
- 只读核对 `.cache/lectures-20261202/question-stem-corpus-6804a3c8151dd93f.json`（`rag-v1-6804a3c8151dd93f`）。总计 3,007 条，参加扫描的知识资料 85 篇、题干 956 道，院校记录 1,966 条。文件 SHA-256 为 `470f0239cd46faf9d6a99c22dbd0042a44406c97d2cb13ad143f5989c55b0e82`。本机 ARM64、Python 3.13.15，先加载 `Corpus`，清空词表、内置词及院校登记缓存后独立计时 9 次，中位数 **62.35 ms**，范围 **61.89–63.00 ms**。计时包含第一次读内置词表及院校登记，不计入语料加载（48.94 ms）。
- 按去空格后的大小写折叠键计，原 716 个，新 889 个，含 241 个内置键。**新收录 174 个、移除占位词“待标注”1 个，净增 173 个。** 新增键按知识点、关键词、完整标题、至少两篇正文直接支持、标题分句的顺序归属，合计如下。允许重复归属时，新键在标题中有 124 个，在正文中有 165 个，有 115 个同时出现。关键词和知识点提供既有词条，此版未产生新键。

| 新增键来源 | 去重归属 | 该来源命中的全部非内置词条（可重叠） |
| --- | ---: | ---: |
| 标题 | 9 | 177 |
| 关键词 | 0 | 295 |
| 知识点 | 0 | 199 |
| 正文 | 165 | 231 |

| 可检索记录 | 至少贡献一个最终词条 | 至少贡献一个新增词条 |
| --- | ---: | ---: |
| 知识资料 | 85/85（100%） | 26/85（30.59%） |
| 题干 | 763/956（79.81%） | 375/956（39.23%） |

贡献按每条记录实际产生并最终登记的完整标题、关键词、知识点或文本片段统计，含与内置表同键的参加项。任意子串命中不计入。

**正文新增词抽样 40 条**。先按标准键排序，再用 Python `Random(20261204).sample` 不放回抽样。

- 有序表、ASCII、帧协议、MSL、先序遍历、主存储器、PCI、物理地址、终止态、面向连接
- 往返时间、主存地址、空闲分区、寄存器、CDMA、进程调度、LRU、设备分配、二级页表、循环单链表
- 顺序存储、显式链接分配、未命中、运行态、指令寄存器、低级调度、ACK、基址寄存器、发送窗口、中序遍历
- 服务器、DIFS、作业调度、MAR、C/S、参考模型、传输层协议、总线带宽、链式存储、基本单位

**拒绝候选前 30 项**。按切分后 3–12 字符、含字母或汉字的正文片段统计，每篇最多一次。按篇数降序、同频按折叠键排序。括号内为篇数。

- `叙述中`（104）、`iii`（93）、`课程习题`（44）、`选项中`（44）、`log`（33）、`计算机`（12）、`过程中`（12）、`n-1`（9）、`1kb`（8）、`个元素`（8）
- `时间片用完`（8）、`说法正确`（8）、`int`（7）、`个结点`（7）、`初始为空`（7）、`因素中`（7）、`情况下`（7）、`0000h`（6）、`mb/s`（6）、`n+1`（6）
- `trap`（6）、`型变量`（6）、`排序算法中`（6）、`操作中`（6）、`时间至少`（6）、`系统中`（6）、`32kb`（5）、`4kb`（5）、`不正确`（5）、`个子网`（5）

“淘汰页”出现在 `lecture-os-clock` 的“淘汰页面”中。两道发布题干（`question-a16d0c6bf76c`、`question-79d3e1e0a91d`）切分出完整的“淘汰页”，满足跨记录门槛。

| 本机问句 | 公开投影 |
| --- | --- |
| 页面置换，如何选择淘汰页？ | `请讲解：页面置换；淘汰页。` |
| 什么是淘汰页？ | `请讲解：淘汰页。` |
| 银行家算法，怎么判断安全状态？ | `请讲解：银行家算法；安全状态。` |
| 页面置换中的Belady异常是什么 | `请讲解：页面置换；Belady异常。` |
| 什么是死锁？／页面置换是什么？ | `请讲解：死锁。`／`请讲解：页面置换。` |
| 运行是什么／数据是什么／什么是方法／时间是什么／结构是什么 | 无投影 |
| 私人分句后接“页面置换，如何选择淘汰页？” | `请讲解：页面置换；淘汰页。` |
| 同一问题附“不要联网” | 无投影 |

### 原始来源路径审查

`source_policy.py:11` 的 `PRIMARY_KNOWLEDGE_SOURCES` 用于站点搜索提示（第 122 行）和原始来源分类（第 91 行）。`core/web_evidence.py:51` 调用 `knowledge_source_label`。第 170 行仅将得到标签的网页加入合格出处，第 200 行检查实际引用是否命中，第 213 行用同一标签生成“【… · 联网来源】”标题。只有被排除的引用时，第 220 行走原有无合格引用分支。另有 `retrieval.py:118` 复用此分类生成本地“已核对出处”标题前缀。

| 原根路径白名单站点 | 公开结构与本次处理 |
| --- | --- |
| `learn.microsoft.com` | 排除 `/archive`、`/answers`、`/community`、`/users` 的站根及带语言地区前缀路径。归档含 MSDN／TechNet 博客及论坛，问答、社区创作及个人资料各有公开入口。保留训练和产品文档。 [归档说明](https://learn.microsoft.com/en-us/archive/) · [Q&A FAQ](https://learn.microsoft.com/en-us/answers/support/qna-faq) · [社区原创内容](https://learn.microsoft.com/community/) · [公开档案路径](https://learn.microsoft.com/en-gb/training/support/faq?pivots=profile) |
| `developer.mozilla.org` | 排除根路径或语言段下的 `blog` 和 `community`。MDN 文档为编辑维护的文档，已退役文档另存 MDN Museum。 [MDN 站点说明](https://developer.mozilla.org/en-US/about) · [社区入口](https://developer.mozilla.org/en-US/community) · [退役说明](https://developer.mozilla.org/en-US/docs/MDN/Writing_guidelines/Howto/Retiring_content) |
| `science.nasa.gov` | 排除 `/blog`、`/blogs` 和 `/science-blogs`。专栏列有任务博文和外部合作者文章。 [博客索引](https://science.nasa.gov/science-blogs/) · [任务博文](https://science.nasa.gov/blog/curiosity-blog-sols-4913-4915-drilling-high-and-low-in-the-boxwork-unit/) · [含客座稿的专栏](https://science.nasa.gov/blogs/notes-from-the-field/2014/02/) |
| `spaceplace.nasa.gov` | 排除含读者作品的 `/art-challenge` 专区。其余已核对页面归 NASA/JPL 教育项目管理。 [投稿页](https://spaceplace.nasa.gov/art-challenge/en/) · [管理说明](https://spaceplace.nasa.gov/about-us/en/) |
| `www.noaa.gov` | 排除已确认的学生博客入口、年刊及公开目录链接指向的具名客座稿。混用的 `/stories` 路径未确认可统一排除。 [学生博客专栏](https://www.noaa.gov/office-education/outreach-communication/eppmsi-and-hollings-scholar-blog/eppmsi-and-hollings-scholar-blog-day-in-life) · [学生博客年刊](https://www.noaa.gov/office-education/hollings-scholarship/eppmsi-and-hollings-scholar-blog-2024-intern-posts) · [客座稿目录](https://www.noaa.gov/content/education/story?page=4) · [NOAA 转载说明](https://www.noaa.gov/office-education/outreach-communication/faq) |
| `www.swpc.noaa.gov` | 核对到 SWPC 官方通知存档和网站托管的外部会议材料样本。附件与其他资料共用文件路径，未确认独立的非官方栏目。所查会议 PDF URL 含百分号编码，已受原路径校验限制。 [官方通知](https://www.spaceweather.gov/products/notifications-timeline) · [外部会议材料](https://www.swpc.noaa.gov/sites/default/files/images/u33/OLCKERS%20SWW%202010.pdf) |
| `docs.python.org` | 核对到 Python 各版本原始文档与官方文档下载归档，未确认同域的非官方栏目。 [文档入口](https://docs.python.org/3/) · [文档归档](https://docs.python.org/3/download.html) |
| `docs.oracle.com` | Oracle Help Center 导向独立域名上的产品博客和社区论坛，未确认文档域内有同类独立栏目。 [Oracle 社区入口说明](https://docs.oracle.com/en-us/iaas/Content/GSG/support/getting-help.htm) · [Oracle 产品博客入口说明](https://docs.oracle.com/cd/E59957_01/doc.123/e59970/GUID-46B91790-B325-4598-9DBC-9D9FD550B033.htm) |

### 回归与离线评测

- 先更新契约，再加入失败测试。首轮专项 `24 failed, 68 passed`，其中 7 项无法投影正文、标题或题干关键词，17 项记录到归档／社区页面仍被分类为原始出处。确认另外两条公开路径后，NASA Space Place 投稿专区与 NOAA 客座稿测试在加规则前均失败。正文抽样发现数值和句式片段，先给现有过滤测试增加断言并复现 1 项失败，再收紧切分边界。最终同一专项 `94 passed, 109 deselected, 2 warnings in 7.93s`，包含官方课程与归档博客混合时仅保留官方课程引用。
- Agent 全量 `1358 passed, 2 warnings in 95.21s`。脚本 `154 passed, 1 warning, 7 subtests passed in 1.37s`。告警来自现有 Starlette／AnyIO 别名和 Pydantic 类配置弃用。
- BM25 与 lexical 均为 `offline`，各 **31/31**，`outcomeAccuracy=1.0`、`referenceHitRate=1.0`。两份报告写入不同的新文件。Git 空白检查通过。

```bash
(cd kaoyan-agent && ../.cache/mcp-pdf-venv/bin/python -m pytest -q)
.cache/mcp-pdf-venv/bin/python -m pytest -q scripts/tests
.cache/mcp-pdf-venv/bin/python scripts/eval-quality.py \
  --cases scripts/fixtures/knowledge-lecture-cases.json --backend bm25 \
  --data .cache/lectures-20261202/question-stem-corpus-6804a3c8151dd93f.json \
  --output .cache/web-policy-audit-20261204.0W1b5yz2/bm25-delivery.json
.cache/mcp-pdf-venv/bin/python scripts/eval-quality.py \
  --cases scripts/fixtures/knowledge-lecture-cases.json --backend lexical \
  --data .cache/lectures-20261202/question-stem-corpus-6804a3c8151dd93f.json \
  --output .cache/web-policy-audit-20261204.0W1b5yz2/lexical-delivery.json
git diff --check
```

## 隔离三端联调、浏览器实测与联网引用诊断（2026-12-04）

- **环境**：本机临时启动三个隔离进程，监听 127.0.0.1 的随机端口：
  - 真实 Python `main:create_app`，读取根 `.env`，使用真实 DeepSeek，联网补查开启。
  - Java `FrameworkSmokeServer`，H2 文件库建在临时目录，Redis 用替身。
  - 前端生产构建，通过 `vite preview` 提供。

  浏览器使用桌面应用内置浏览器的独立标签，注册临时账号，只开启“允许调用外部模型”，不勾选任何私人数据类别。日常三端、MySQL、Redis 均未运行，也未启动。结束后已停止三个进程，并删除临时 H2 库。
- **联调发现的脚本缺陷**：12-02 加入资料页链接后，Java 的 `ResultResourceLinks` 会查询 `document`、`question`、`school` 表。`scripts/smoke-current.py` 只加载了 `schema-test.sql`，H2 也没有把 `YEAR` 设为非关键字，因此真实 Python 一返回带引用的结果，对话就显示“生成失败或输出未通过校验”。原有 smoke 使用 `tests.wire_app` 替身，不返回引用，所以一直没有暴露这个问题。
- **修复**：
  - smoke 的 H2 连接串改为 `NON_KEYWORDS=USER,YEAR`，表结构改为 `schema-test.sql`、`schema-practice.sql`、`schema-school-test.sql` 三份，与 `ConversationIntegrationTest` 的组合一致。
  - smoke 的“重启恢复”检查会在同一个文件库上再次建表，所以 `schema-school-test.sql` 的两张表改为 `CREATE TABLE IF NOT EXISTS`，与另外两份脚本的写法一致。
  - 修改后重新生成测试类路径，`scripts/smoke-current.py --browser-check` 15 项通过。Playwright 使用本机 Chrome（`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`），没有下载浏览器。
- **浏览器实测**（修复后的隔离环境，每个问句请求一次）：

  | 问句 | 结果 |
  | --- | --- |
  | 银行家算法，怎么判断安全状态？ | Java 任务 SUCCESS，outcome=COMPLETED，`mode=ai`，用 1 次模型调用。引用为本地讲义 `lecture-os-deadlock-avoidance#0`，关联题目 1 道，资料页链接正常生成。模型判断本地资料足够，没有报告缺口，所以本轮没有联网。 |
  | 什么是线索二叉树？ | outcome=COMPLETED，`mode=fallback`，用 2 次模型调用。联网补查已发出，但被 `web_citation_count` 拒绝，与同步入口抽查的结果相同。 |

- **`web_citation_count` 诊断**：用临时脚本调用 `ModelClient.generate_web_answer`，只打印搜索来源和模型引用的域名与路径，不改产品代码。真实请求共 2 次：
  - `请讲解：线索二叉树。`：搜索完成，返回 13 个来源，模型给出 9 条引用。引用的网页来自 kepuchina、developer.aliyun.com、北大数学学院课件、南大网盘，都不在 `config/reference-hosts.json` 中。白名单内只搜到 hello-algo 的 release 下载链接，不属于 `AUTHOR_REPOSITORIES` 的 `/blob/` 路径，所以没有来源标签。
  - `请讲解：银行家算法；安全状态。`：搜索完成，返回 14 个来源，其中有带标签的 OSTEP 中文版第 32 章和 MIT OCW。模型的 6 条引用却来自 NYU、CMU 课件和 developer.aliyun.com，都不在白名单内。
  - 结论：有效引用数为 0 是因为模型实际引用的网页不在原始出处白名单内，不是 URL 规范化错误。结果取决于模型这一次选了哪些来源；同一问句在 12-04 早些时候的抽查中曾引用 OSTEP 并通过核对。按现有契约，这种情况下回答被拒绝，属于预期行为。是否扩大原始出处白名单（例如高校课程页），或在提示词中要求只引用白名单页面，属于来源政策取舍，本轮未改动。
- **未修改、需决定**：
  - 联网核对失败后，结果仍标为 COMPLETED，并保留本地要点。12-04 抽查中这些要点没有回答线索二叉树本身。
  - 前端 `TaskResultView` 只渲染 `resourceLinks` 和 `relatedQuestions`，不渲染 `references`，用户看不到引用出处和联网来源标签。
- **Java**：`schema-school-test.sql` 修改后，在 `kaoyan-B` 设置 `PYTHON_EXECUTABLE` 为虚拟环境 Python，运行 `bash mvnw -B verify`，结果 `Tests run: 284, Failures: 0, Errors: 0, Skipped: 2`，BUILD SUCCESS。第一次运行没有设置 `PYTHON_EXECUTABLE`，`AgentChainTest` 和 `ConversationIntegrationTest` 因找不到 `python` 共报 41 个错误，属于环境问题，README 已写明需要设置该变量。
- **未运行**：公网部署、真实 MySQL 与 Redis、日常服务。

## 独立审查与修复（2026-12-04）

- **审查方式**：由宿主的全新只读子 Agent（与实现词表的 Codex 不是同一执行器）审查本轮全部未提交改动。它只读，不改文件；用本地 TestClient 复现问题，模型关闭。
- **缺陷一（已修复）**：逗号合并改动后，`public_subquestion` 返回的是去掉逗号的合并文本，不再是用户原文的子串。`agents/planning.py` 和 `agents/resolver.py` 用 `str.replace(public.text, "")` 从原文中切掉公开分句，这一步因此切不掉。结果是复合计划丢掉一个专家，而回答仍是 COMPLETED。例如“整理成笔记；页面置换，如何选择淘汰页？”只剩 KNOWLEDGE_QA，NOTE 步骤被丢掉。
  - 修复：`public_subquestion` 改为返回原文中带逗号的连续片段。新增 `join_topic_comma`，只在 `project_web_question` 处理知识问句时去掉逗号、合并两句，复用同一套 `_topic_prefix` 校验。外发投影的结果不变。
- **缺陷二（已修复）**：本轮把复合计划里 KNOWLEDGE 步骤的 `userInput` 一律换成了用户原文，丢掉了指代改写后的 `standaloneQuery`。例如“分析学情并解释这个协议的可靠传输”，KNOWLEDGE 收到的是原文，不是“…TCP可靠传输”。
  - 修复：KNOWLEDGE 步骤恢复使用 `standaloneQuery`。只在联网开启时把用户原文作为 `general_question` 传入，仅供联网判断使用。
- **测试**：
  - `test_topic_before_comma_joins_only_an_action_question` 改为同时断言公开分句是原文子串和外发投影，共 9 例。
  - 新增 `test_comma_topic_keeps_every_compound_step` 2 例。
  - 新增 `test_compound_knowledge_step_uses_the_resolved_query`。
  - 对照验证：只撤回缺陷一的修复时 6 项失败；只撤回缺陷二的修复时新测试失败；两项修复都在时全部通过。
  - Python 全量 `1363 passed, 2 warnings`，`scripts/tests` `154 passed, 7 subtests passed`。BM25 与 lexical 讲义评测各 31/31，`outcomeAccuracy=1.0`、`referenceHitRate=1.0`。
- **审查提出、本轮未改的建议**：
  - 正文抽词会让“基本单位”“当前进程”“服务器”等较泛的词也能单独生成 `请讲解：<词>。` 外发。外发只有固定模板加语料词，没有隐私风险，但搜索质量可能较差。可以考虑把正文词限制为只用于两项问法，或者扩充停用表。
  - 首次构建词表在事件循环中同步执行，本机约 62 ms。
- **审查确认无问题**：来源路径正则、`ResultResourceLinks` 前缀匹配、smoke 与 `schema-school-test.sql` 的修改。
- **修复后复核**：`scripts/smoke-current.py --browser-check` 重跑，15 项通过，报告为 `.cache/smoke-review-fix-20261204.json`。本节修复只涉及 Python 代码和文档，所以没有重跑 Java verify 和真实模型的浏览器实测。

## 高校课程资料纳入原始出处（2026-12-04）

- **决定**：用户决定把高校课程页纳入普通知识联网补查的原始出处。范围只包括上一节诊断中真实搜索返回过的 6 个站点，按课程路径收录，来源标签为“高校课程资料”。契约见搭建文档联网降级契约中的“2026-12-04 高校课程资料”。
- **实现**：由 Codex 完成（会话 `01a24022-8816-70b2-9daf-92063443e046`），我审核。
  - `source_policy.UNIVERSITY_COURSE_SOURCES` 为每个站点配置课程路径规则和 `site:` 搜索提示。
  - 这 6 个域名写入共享的 `config/reference-hosts.json`，Java 的 `ReferenceSourcePolicy` 继续按这份清单校验引用域名。
  - Codex 的离线验证记录在 [当前框架适配](当前框架适配.md) 的同日小节。
- **审核时补测的边界网址**（只读）：

  | 情况 | 示例 | 结果 |
  | --- | --- | --- |
  | 路径穿越 | `/courses/../~x`、`/courses/%2e%2e/` | 拒绝 |
  | 大小写不符 | `/Courses/` | 拒绝 |
  | 显式端口 | `:443` | 拒绝 |
  | 带查询参数 | `?y=1` | 拒绝 |
  | CMU 个人主页 | `/~bryant/` | 拒绝 |
  | CMU 课程目录 | `/~410-f16/` | 接受 |
  | 域名大写 | — | 接受 |

- **测试**：
  - Python 全量 `1396 passed, 2 warnings`。
  - `scripts/tests` `154 passed, 7 subtests passed`。
  - BM25 与 lexical 讲义评测各 31/31。
  - Java `PYTHON_EXECUTABLE=… bash mvnw -B verify`：`Tests run: 284, Failures: 0, Errors: 0, Skipped: 2`，BUILD SUCCESS。
  - `git diff --check` 通过。
- **真实 DeepSeek 复测**：使用上一节的诊断脚本，只记录来源和引用的域名，共 2 次请求。

  | 外发问句 | 搜索来源 | 引用 | 结果 |
  | --- | --- | --- | --- |
  | `请讲解：线索二叉树。` | 14 | 8 | 通过，留存 1 个合格来源：北大数学学院数据结构课件 |
  | `请讲解：银行家算法；安全状态。` | 12 | 6 | 6 条引用全部是 Cornell、Colorado State、NYU 的课程页；通过，留存 3 个合格来源 |

  修改前，这两个问句都被 `web_citation_count` 拒绝。
- **遗留**：
  - 来源标题直接取自搜索结果，PDF 课件的标题可能不可读。本次线索二叉树的来源标题是一行代码片段。
  - 普通知识回答只要有 1 个合格引用就保留全文，白名单外的引用只是被丢弃，不会删除对应的语句。线索二叉树的回答也引用了 kepuchina 和南大网盘的内容。这是既有契约，本轮没有改动。
  - hello-algo 的 release 下载地址属于允许的域名，但不在作者仓库的 `/blob/` 路径内，所以没有来源标签。
  - 未运行：日常服务加载新版、浏览器实测、公网部署。

## 依据来源展示、逐句核对与失败状态（2026-12-04）

- **用户决定**：修复上一节遗留的四项问题，由 Codex 实现、我审核。契约见搭建文档联网降级契约中的“2026-12-04 依据来源展示、逐句核对与结果状态”，由我先行写入。实现分两路并行：
  - Python：Codex 会话 `01a24033-f47e-7242-a059-311cfe847c73`，返工两次。
  - 前端：Codex 会话 `01a24033-f47e-75b3-9672-12b529b28601`。
- **实现**：
  - **来源标题**：`core/web_evidence._reference_title`。标题有效文字少于 4 个，或带代码样式时，改用“域名 · 文件名”作为标题。
  - **逐句核对**：普通知识回答按引用区间定位语句。某句只被不合格来源引用、没有合格来源覆盖时删掉这句，结果标记为 `partial`。不合格引用没有有效区间，或删到正文为空时，整条拒绝。
  - **失败状态**：`agents/knowledge._with_web` 新增 `gap_scope` 和 `gap_text` 参数。
    - 模型报告的缺口就是整题（为空、不在原文中，或去空白和问号后与整题相同）时，结果改为 UNSUPPORTED。
    - 缺口只是一部分时，结果保持 COMPLETED，提示引用缺口原文。
    - 是否整题与外发收窄的范围分开判定。
  - **前端**：新增 `TaskReferencesView.vue`，经由 `TaskResultView` 覆盖主聊天、悬浮助手、任务历史（含旧格式）、错题辅导和择校结果。旧版刷题总结也接入了这个组件。只有 `https:` 地址才生成新标签页链接，并带 `rel="noopener noreferrer"`。回答导出不变。
- **审核返工**：
  - **缺口判定**：第一版只要缺口片段不能单独外发，就判为整题。这样“银行家算法，怎么判断安全状态？”在本地已部分覆盖时，也会被标成“资料未覆盖”；部分缺口的提示还引用了整句问题。已改为按模型报告的缺口原文判定，提示只引用出现在用户原句中的缺口文字。
  - **网址片段**：隔离联调中，“什么是线索二叉树？”的联网来源地址是 `…/lecture6.pdf#2#2#2`。Python 接受了它，但 Java 用 `URI.create` 解析时，片段中再出现 `#` 会报错，结果被判 `RESULT_VALIDATION_FAILED`，页面显示“生成失败”。这个问题在本轮之前就存在：此前联网成功的结果从未经过 Java 保存。已补充“来源网址规范”契约，并做了两处修改：
    - 普通知识来源一律去掉页内片段；
    - 共用的 `validate_url` 拒绝 Java URI 不接受的字符和片段内的 `#`。
- **审核时核对的点**：
  - 引用区间与 Python 字符下标一致：真实返回中各区间截出的文字就是对应的中文句子，区间从上一句的句号起算，不影响按重叠判断。
  - 前端没有使用 `v-html`。
  - `PracticeSession` 重构前后，成功、失败、异常三种情况的展示逐段对照一致。
- **测试**：
  - Python 全量 `1468 passed, 2 warnings`；`scripts/tests` `154 passed, 7 subtests passed`。
  - 讲义评测 BM25 与 lexical 各 31/31。
  - 前端 `npm run build` 通过。Playwright 全量 `320 passed (4.1m)`，Codex 报告的收尾卡住没有复现。
  - smoke `--browser-check` 15 项通过，报告为 `.cache/smoke-refs-final-20261204.json`。
  - Java 本轮未改，没有重跑 verify。上一次 284 项通过。
  - Codex 修改了两处已有测试的预期，均因契约变化，已逐个确认：Cornell TA 页唯一一句被删后改为 `web_citation_not_supported`；混合来源用例改为断言删去末句。
- **真实 DeepSeek 抽查**（诊断脚本只记录域名、区间和摘要文字）：
  - 线索二叉树：只被科普中国、阿里云引用的语句被删去，保留北大课件支撑的 3 段，`partial=True`，标题显示 `www.math.pku.edu.cn · lecture6.pdf`。
  - 银行家算法（两次）：讲“安全序列”的一句被删去。它被 Cornell TA 页和 CMU 课件共同引用，但这次搜索返回的 CMU 地址是 `http://`，按 HTTPS 规则不合格。删句后，下一句“若找不到这样的序列”失去了指代对象。
- **隔离三端加浏览器实测**（真实 Python 与 DeepSeek、临时 H2 的 Java、前端生产构建，独立临时账号，只开启模型授权）：
  - 首次：“什么是线索二叉树？”联网成功后，Java 报 `RESULT_VALIDATION_FAILED`，即上面的片段问题。
  - 修复后重启，两次提问：
    - 第一次联网被 `web_citation_not_supported` 拒绝。结果显示“资料未覆盖”，提示为“本地资料未直接覆盖所问内容。联网解答未能完成……”，本地要点和“依据来源（1）”都正常显示。
    - 第二次联网成功并删减了句子。结果显示“部分内容未能通过联网核对”。依据来源列出“高校课程资料 · www.math.pku.edu.cn · lecture6.pdf”和“联网来源”标签，链接已去掉片段，`target=_blank`、`rel=noopener noreferrer`。
    - 任务历史详情同样显示依据来源。
    - Java 没有报错。
  - 结束后已停止三个进程，并删除临时 H2 库。
- **遗留**：
  - 逐句删减可能让后文失去指代对象，例如“这样的序列”。
  - 搜索结果中的 `http://` 课程页一律不采信。
  - 是否联网补查，以及哪些来源被引用，取决于模型每一轮的选择，结果不稳定。
- **未运行**：日常服务加载新版、真实 MySQL 与 Redis、公网部署。

## 删句连带、来源地址规范与短期缓存（2026-12-04）
- **用户决定**：修复上一节的三项遗留，由 Codex 实现、我审核。“结果不稳定”一项由用户选择加短期缓存。契约见搭建文档联网降级契约中的“2026-12-04 删句连带、来源地址规范与短期缓存”，由我先行写入。Codex 会话 `01a240f5-b0b2-7073-8d72-90e8244b12f8`。
- **根因**：
  - **指代断裂**：`_remove_statements` 把每句当作独立单元，后句的“这样的序列”指向被删的前句。
  - **http 课程页**：`validated_knowledge_result_url` 直接调用只收 HTTPS 的 `validate_url`。把“来源是否可信”和“链接能否安全打开”混为一谈，所以白名单出版方的 `http://` 结果也被整条拒绝。
  - **北大证书**：审核时实测发现另一个问题。北大课件的证书为 `*.pku.edu.cn`，不覆盖 `www.math.pku.edu.cn`，浏览器打开此前保存的 `https://www.math.pku.edu.cn/…` 会报证书错误。`http://www.math.pku.edu.cn/…` 会跳转到 `https://math.pku.edu.cn/…`，后者返回 PDF。其余五个课程域名的 HTTPS 均正常。
  - **不稳定**：联网请求已是 `temperature=0`，波动来自实时搜索结果和模型挑选引用，是否联网还取决于本地回答报告的缺口。
- **实现**：
  - **删句连带**：`core/web_evidence.py` 删句时，同一行中其后的语句一并删去。删句后不再覆盖保留语句的合格出处从 `references` 中撤下，由后续合格出处补足，仍至多三个。招生与考情分支不变。
  - **地址规范**：`source_policy.py` 将普通知识来源表内域名的 `http://` 结果升级为 `https://`，并将 `www.math.pku.edu.cn` 规范为 `math.pku.edu.cn`，共享清单新增该域名。共用的 `validate_url` 仍只收 HTTPS。
  - **缓存**：`core/model.py` 新增进程内 256 条 LRU 缓存，`KNOWLEDGE_WEB_CACHE_TTL_SECONDS` 默认 86400 秒。
- **审核返工**（由我修改）：区间不覆盖任何语句的合格引用（如只框住句号），在有删句时会被撤下，没有删句时却保留，前后不一致。已改为一律保留，并补充回归用例，确认它在修改前失败。
- **测试**：
  - 复现用例 6 个（删句连带、来源撤下、http 升级、北大规范域名 3 个参数）在修复前全部失败，修复后通过。Codex 新增 41 个参数化用例，我补 1 个。
  - 既有用例只调整了北大规范域名相关的 3 处期望，已逐一核对。
  - Python 全量 `1516 passed, 2 warnings`；`scripts/tests` `154 passed, 7 subtests passed`。讲义评测 BM25 与 lexical 各 31/31。
  - Java `./mvnw -B verify`（`PYTHON_EXECUTABLE` 指向项目虚拟环境）：BUILD SUCCESS，284 项运行、0 失败、2 项跳过。其中 `ReferenceSourcePolicyTest` 确认打包清单与新增 `math.pku.edu.cn` 后的 `config/reference-hosts.json` 一致。
- **真实 DeepSeek 抽查**（同一进程，诊断脚本只记录域名、区间和摘要）：
  - “银行家算法，怎么判断安全状态？”：
    - 搜索返回的 Cornell `courses/cs4410/2013su` 和 Colostate `~cs370` 课件均为 `http://`，升级后都作为“高校课程资料”被采用。
    - 只被 LSU 个人目录引用的一句和只被 GitHub 引用的例子段被删去，`partial=True`。
    - 同一问题第二次命中缓存，未发请求，结果一致。
  - “什么是线索二叉树？”：模型只引用了科普中国，被 `web_citation_not_supported` 拒绝。搜索结果里有北大课件，但模型没有引用。缓存不能消除首次请求的波动，失败结果也不写入缓存。
- **未运行**：
  - 前端（本轮未改）；
  - 隔离三端与浏览器复测；
  - 日常服务加载新版、真实 MySQL 与 Redis、公网部署。
- **遗留**：
  - 首次请求的引用选择仍由模型决定，可能只引用不合格来源而整条失败。
  - 缓存只在单个 Python 进程内有效，多实例部署时各自缓存。

## 首次联网失败的根因与三轮修复（2026-12-04）
- **用户要求**：继续修复上一节的两项遗留，由 Codex 实现、我审核。Codex 会话 `01a24107-57b7-7d63-b24b-08a6923d9742`，续接三次。
- **多实例缓存**：不改代码。按搭建文档 10.5 节，当前的单实例锁和进程内调用计数本来就不支持多实例，扩容前需要共享的持久控制。缓存与它们同属单进程状态，已写入同一条限制。
- **测量方法**：
  - 临时脚本直接调用 `ModelClient.generate_web_answer`，关闭缓存，接真实 DeepSeek。
  - 问题为“什么是线索二叉树？”“银行家算法，怎么判断安全状态？”“什么是快表？”“什么是滑动窗口？”“什么是哈夫曼树？”，每轮每题 3 次。“什么是滑动窗口协议？”不在公开词表中，没有发请求，已换掉。
  - 只记录搜索语句中 `site:` 的条数、被引用的域名和结果；原始返回只存放在本机临时目录。
- **根因与修复**：
  1. **提示与核对规则不一致**：
     - 旧提示只要求“优先使用”范围内出处，允许引用范围外站点。核对时只认范围内来源，结果模型大量引用科普中国、知网，这些句子被删，严重时整条失败。
     - 第一版改为“每条搜索都带 `site:`、只引用范围内结果”。范围外引用随之减少，但模型只在无关范围（hello-algo、OSTEP、MDN）里搜索，于是出现“未找到原始出处”。
     - 第二版放宽为“以带 `site:` 的搜索为主，可另加一条主题搜索”，引用规则不变。
  2. **合格来源的确定性漏判**：
     - Colostate 地址中的 `%7E`（即 `~`）：按 RFC 3986 解码非保留字符；
     - `www.ocw.mit.edu`：建立别名映射，与北大一样处理；
     - CMU 暑期学期后缀 `m`、`n`，以及 `/afs/cs/academic/class/<课程>-<学期>/www/` 课程路径；
     - 北大 `/courseware/` 课件目录。
  3. **结尾参考段**：三轮中分别出现了无标题链接列表、“参考出处：[…](…)；[…](…)”单行，以及“参考出处：”独占一行再接列表三种写法，都被整条判为 `web_answer_invalid`。第三次起按止损规则不再逐个补，收敛为一条通用判定。
- **真实对比**（各轮为当时代码的实测结果）：

| 轮次 | 调用 | 失败 | 删句 | 引用了不合格来源的调用 | 正文保留比例 |
| --- | --- | --- | --- | --- | --- |
| 改前基线 | 18 | 4 | 6 | 14 | 0.81 |
| 提示第一版 | 15 | 4 | 5 | 8 | 0.65 |
| 加漏判修复 | 15 | 4 | 3 | 6 | 0.82 |
| 提示第二版加 CMU、单行列表 | 15 | 3 | 4 | 8 | 0.76 |

- **最终代码回放**：用最终代码离线回放后三轮共 45 次真实返回，每轮均为 13/15 成功。此前因结尾参考写法或来源漏判失败的 5 次全部转为成功。剩余 6 次均为 `web_citation_count`，有两种情况：
  - 搜索结果中有合格来源，模型仍回答“未找到原始出处”；
  - 定义句只引用百科类站点被删，同一行中指代它的后文随之删去。
- **测试**：
  - 每轮复现用例都在修复前失败、修复后通过；
  - Python 全量 `1567 passed, 2 warnings`；`scripts/tests` `154 passed, 7 subtests passed`；讲义评测 BM25 与 lexical 各 31/31。
  - Java、前端与共享域名清单本轮未改，没有重跑。
- **遗留**：
  - 剩余约 13% 的首次失败由模型自身的选择造成，降级流程照常保留本地要点。要进一步降低，需要在失败时用本轮合格的搜索结果再请求一次。这会改变“单个公开分项至多一次”的预算契约，需要另行决定。
  - 测量样本小（每轮 15 次），各轮差异处在波动范围内，只能说明方向。
- **未运行**：
  - 隔离三端与浏览器复测；
  - 日常服务加载新版、真实 MySQL 与 Redis、公网部署。
