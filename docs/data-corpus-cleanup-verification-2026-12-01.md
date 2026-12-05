# 院校层次补全、知识库扩展与语料清洗验证（2026-12-01）

范围只包括本机：日常库 `kaoyan_dev` 和本机 `.cache` 下的语料与索引。线上服务器、数据库结构及迁移、Java 和前端代码都没有改动。实现分支为 `feat/data-corpus-cleanup`。院校层次清单和知识草稿由 Codex 按委托契约生成，经当前会话验收、用户审阅批准后写入。

## 起点（只读核对）

- `school` 共 276 校，其中 155 校的层次为空。这 155 校都是 11-18 分数统计导入时新增的；另外 121 校已在 [11-01](school-metrics-verification-2026-11-01.md) 核对过层次。
- `school_detail` 共 797 条，全部为 2027 年：官方事实 15 条、AI 辅助核对 44 条、采集待核实 738 条。有 109 组同校同专业记录看似重复，实为不同研究方向。
- 当时加载的语料为 `rag-v1-e7428ea45d6cc930`，共 1985 条，其中 408 知识只有 19 篇。按 `config/exam-408-chapter-map.json` 的 27 章划分，有 10 章没有资料。
- 有 16 组目录记录正文完全相同：全日制与非全日制、普通计划与专项计划、初试外语不同的记录，差别只写在 metadata 里，正文没有体现。

## 院校层次

- 依据教育部 985 名单、211 名单和 2022 年第二轮“双一流”名单，逐校核对 154 所：14 所为双一流，140 所为普通本科。“普通本科”是本平台的展示分类，沿用 11-01 的做法。华北计算机系统工程研究所不是高校，层次保持为空。已有层次的 121 校与名单对照，没有冲突。
- 清单在 `outputs/school-levels-20261201/`，SHA-256 为 `8614b255f351db0f302247ff655b755c97409273a41446fdd809bc9622a6ec14`。写入工具为 `scripts/import-school-levels.py`。
- 写入流程：只读预览，在随机隔离库预演并演练回滚，再用 `--apply --expected-sha` 写入。所有更新在同一事务内，每条都要求校名一致、层次仍为空，有一条不满足就整体回滚。写入时保留原有的 `updated_at`。
- 回读结果：普通本科 145、211 共 76、985 共 39、双一流 15，层次为空的 1 所；清单与数据库逐条比对，不一致的为 0。写入前的 `school` 表备份在 `.cache/school-levels-20261201/operations/`，该目录被 Git 忽略。

## 知识库扩展

- 新增 21 篇资料，覆盖原来没有资料的 10 章：输入输出管理 3 篇，其余每章 2 篇。
- 来源包括 hello-algo（CC BY-NC-SA 4.0）、Computer Networks: A Systems Approach（CC BY 4.0）、MIT OCW 6.004／6.033／6.828（CC BY-NC-SA 4.0）、RFC 791／1812／1034／9110，以及 OSTEP（磁盘调度 1 篇）。OSTEP 由作者免费公开，但不是开放许可，使用方式经用户确认：只依据原文自行撰写中文摘要，不复制原文。
- 指令系统两篇以 MIT 6.004 的 Beta 指令集为例，其中的位宽只适用于 Beta。
- 审阅稿为 `outputs/knowledge-expansion-20261201/review.md`，用户已逐篇批准。批准版存为 `kaoyan-agent/knowledge/reviewed-knowledge-expansion-20261201.json`。
- 数字写法：技术数值（位宽、字节数、范围、比特值等）一律用阿拉伯数字，因为 `grounding.numbers_supported` 只识别阿拉伯数字；“两个站”“第一步”这类普通计数用中文。测试会检查批准版只改了状态和计数措辞，没有新增或改动任何数值。
- 学习资料页：用 `scripts/import-knowledge-documents.py` 按“标题＋科目”判重后写入。流程同样是只读预览、隔离库预演（插入 21 篇、重复导入不改变已有数据），再写入日常库。`document` 表从 36 篇增加到 57 篇；写入前的备份在 `.cache/knowledge-expansion-20261201/operations/`。

## 语料清洗与新版本

- 目录正文模板抽成共用函数 `catalog_content`（位于 `scripts/build-school-catalog-corpus.py`），正文补写学位、学习方式、招考类别和初试科目，连续空白合并为一个空格，metadata 不变。
- 新增 `scripts/refresh-catalog-content.py`：在当前语料上只重写目录记录的 `content`，不从快照重建，因此不会丢失后来叠加的分数统计、V17 状态统一和概念资料。782 条目录记录只有 `content` 变了，同文记录从 16 组降为 0 组，最长正文 120 字。
- `scripts/build-reviewed-concept-corpus.py` 新增可重复使用的 `--concepts` 参数，只接受 verified 状态的 knowledge 资料，id 不能重复。
- 最终语料为 `.cache/corpus-cleanup-20261201/reviewed-concept-corpus-6d48abc9af68cd0b.json`，releaseId 为 `rag-v1-6d48abc9af68cd0b`，共 2006 条，其中知识 40 篇。向量索引建在 `.cache/corpus-cleanup-20261201/index`，共 1225 个资料块，模型为 `BAAI/bge-small-zh-v1.5`。
- 旧语料和旧索引保留，可以回滚。分数统计的数值和质量标记、`school_detail` 的备注都未改动。备注是服务器同步时识别专业记录的依据之一，只在本机修改会导致下次同步插入重复行。

## 测试

- 新增章节的检索回归使用 `scripts/fixtures/knowledge-expansion-cases.json`，在新语料上 lexical、bm25、hybrid 三种后端均为 11/11。评测报告没有出现向量回退提示，但没有单独确认 hybrid 实际走了向量检索。
- `scripts/tests` 共 148 项通过（另有 7 个子测试通过）。新增测试覆盖层次导入、目录正文、概念参数、资料导入，以及批准版的数字写法。
- 用 `.cache/mcp-pdf-venv` 运行 `kaoyan-agent` 全量 pytest，结果为 1199 项通过、0 失败。本轮没有修改 `kaoyan-agent/tests`。这个数量与 11-20 记录中的 1282 项不同，原因未排查。

## 未运行与遗留

- 2026-12-02 经用户确认，本机 `.env` 的 `RAG_DATA` 和 `RAG_INDEX` 已切换到新版本，`RAG_BACKEND=hybrid` 不变。按 `.env` 加载后核对：releaseId 为 `rag-v1-6d48abc9af68cd0b`，共 2006 条，其中知识 40 篇，索引就绪标记存在。切换前的这两行保存在 `.cache/corpus-cleanup-20261201/env-rag-before.txt`。切换时 Agent 没有运行，下次启动生效；之后未启动 Agent 做实际问答。
- 未运行：真实模型、Java verify、前端构建、浏览器联调和线上服务。
- 隔离库预演留下的 `kaoyan_realdata_verify_*` 临时库目前共有 16 个，含历史预演留下的，未清理。
