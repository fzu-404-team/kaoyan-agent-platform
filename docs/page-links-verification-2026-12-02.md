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
