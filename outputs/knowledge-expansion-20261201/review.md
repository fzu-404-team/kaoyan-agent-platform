# 408 知识库零覆盖章节补充审阅稿

本批共有 21 篇中文摘要草稿，覆盖 10 个章节。输入输出管理 3 篇，其余章节各 2 篇。全部标记为 `draft`，待用户逐篇确认。正文中的明确数值采用阿拉伯数字。原文快照存于 Git 忽略的 `.cache/knowledge-expansion-20261201/`。

**指令系统适用范围** 两篇均以 MIT 6.004 的 Beta 指令集为例，字段位宽和寻址规则仅适用于该实例。408 教材及试题中的指令格式按题目给定的定义判断。

**需用户确认 OSTEP 许可** 《磁盘调度的 FCFS、SSTF、SCAN 与 C-SCAN》依据作者免费公开的 OSTEP 原文撰写。原书未采用开放许可，此条在确认使用权限前保留为草稿。[OSTEP 原文](https://pages.cs.wisc.edu/~remzi/OSTEP/file-disks.pdf)

## 覆盖一览

| 科目 | 章节 | 篇数 | 草稿标题 |
| --- | --- | ---: | --- |
| 数据结构 | 图 | 2 | 图的邻接矩阵与邻接表、图的广度优先遍历与访问标记 |
| 数据结构 | 排序 | 2 | 快速排序的基准划分、归并排序如何合并两个有序区间 |
| 计算机组成原理 | 指令系统 | 2 | Beta 指令格式中的操作码、寄存器和立即数、Beta 装载和存储指令怎样计算有效地址 |
| 计算机组成原理 | 总线 | 2 | 总线地址与数据分时复用、总线仲裁的链式授予与优先顺序 |
| 操作系统 | 文件管理 | 2 | 文件目录项、inode 与硬链接、文件管理的空闲块位示图 |
| 操作系统 | 输入输出管理 | 3 | 机械磁盘调度为何调整请求顺序、磁盘调度的 FCFS、SSTF、SCAN 与 C-SCAN、键盘设备的中断与内核输入缓冲 |
| 计算机网络 | 物理层 | 2 | 曼彻斯特编码如何恢复时钟、传输介质如何承载信号 |
| 计算机网络 | 数据链路层 | 2 | CRC 循环冗余校验的模二除法、共享以太网 CSMA/CD 与最小帧长 |
| 计算机网络 | 网络层 | 2 | IPv4 分片偏移、DF 与 MF 标志、IPv4 路由选择的最长前缀匹配 |
| 计算机网络 | 应用层 | 2 | DNS 递归查询与非递归应答、HTTP 请求方法的幂等性 |

## 来源与审阅事项

- 《Hello 算法》4 篇与 MIT OCW 8 篇采用 CC BY-NC-SA 4.0。后续如发布，须保留署名与相同许可并遵守非商业条款。Systems Approach 4 篇采用 CC BY 4.0。RFC 4 篇仅摘要标准定义性事实，许可字段记录 IETF Trust Legal Provisions。 [《Hello 算法》许可](https://github.com/krahets/hello-algo/blob/e6bd76fb753374929829a9cfb1d330d4c85ad82e/LICENSE) [MIT OCW 使用条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/) [Systems Approach 许可](https://github.com/SystemsApproach/book/blob/ed40b37e5e5845ddc22671c231b57764753fb213/LICENSE) [IETF Trust Legal Provisions](https://trustee.ietf.org/documents/trust-legal-provisions/)
- MIT OCW 6.033 对照到达顺序和按磁道重排，6.828 讲义另说明了 xv6 的 FIFO 排队。本轮在允许路径内未找到明确讲全 FCFS、SSTF、SCAN 和 C-SCAN 的 MIT OCW 原文，新增草稿使用 OSTEP 对照调度策略，许可待单独确认。[MIT 6.033 讲义](https://ocw.mit.edu/courses/6-033-computer-system-engineering-spring-2018/pages/week-4/lecture-7-outline/)
- 未采用的候选包括以太网交换机转发和 ARP 地址解析。前者试探的 `switching/ethernet.rst` 在固定提交返回 404，链路层改用已取得原文的共享以太网冲突检测。后者取得了 RFC 826 原文，但该页面没有本次要求的 `#section-x` 锚点，网络层选用 IPv4 最长前缀匹配。没有章节因此缺篇。

## 按章节逐篇审阅

### 数据结构 · 图（2 篇）

#### 图的邻接矩阵与邻接表

- **编号** `expansion-ds-graph-representation`
- **原文定位** 9.1「图的表示」下的「邻接矩阵」「邻接表」（作者 靳宇栋（krahets）与《Hello 算法》贡献者）。[查看原文](https://github.com/krahets/hello-algo/blob/e6bd76fb753374929829a9cfb1d330d4c85ad82e/docs/chapter_graph/graph.md)
- **原文版本** `git-blob-c38240b0f75e7d554f7a997dfd0a0a514e9b59b2`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://creativecommons.org/licenses/by-nc-sa/4.0/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

表示图时，可先给每个顶点分配 1 个下标。对于无权图，邻接矩阵用 2 个下标定位行和列，在对应格子保存是否存在边。若图无向，同一条边在交换行列后仍然存在，因此矩阵沿主对角线对称。已知 2 个顶点的下标，直接读 1 个格子就能判断它们是否相邻。但即使许多顶点互不相邻，矩阵也要为所有顶点对分配位置，空间随顶点数的平方增长。邻接表则给每个顶点保存实际相邻的顶点，空缺的边不占表项。逐项访问 1 个顶点的邻居时，可直接走它的表；采用普通链表实现时，判断指定顶点是不是邻居通常需要扫描这张表。边很少时，节省空间与查询单条边的代价可以分别比较。

**与原文核对要点** 对照矩阵图检查行列下标及无向对称；平方空间只指矩阵；扫描代价限定为普通链表实现。

#### 图的广度优先遍历与访问标记

- **编号** `expansion-ds-graph-traversal`
- **原文定位** 9.3「广度优先遍历」的算法实现、顺序问答与复杂度分析（作者 靳宇栋（krahets）与《Hello 算法》贡献者）。[查看原文](https://github.com/krahets/hello-algo/blob/e6bd76fb753374929829a9cfb1d330d4c85ad82e/docs/chapter_graph/graph_traversal.md)
- **原文版本** `git-blob-d98272b90d5e2693574612ce77be0ba59a9abf70`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://creativecommons.org/licenses/by-nc-sa/4.0/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

用广度优先遍历从 1 个顶点出发时，先把起点记为已发现并加入队列。每次取出队首，再按邻接表顺序检查它的邻居。遇到尚未发现的顶点，先做标记，再排到队尾。这样若 2 个已发现的顶点都与同一个新顶点相邻，后 1 次检查就不会重复把它入队。队列先进先出，离起点较近的 1 层会先处理，同一层内部的访问顺序随邻居的检查顺序变化。队列清空时，起点可达的部分已经遍历完。若无向图连通且采用邻接表表示，每个顶点入队和出队各 1 次，每条边从 2 端各扫描 1 次，总时间与顶点数和边数之和同阶；保存队列和访问标记的额外空间与顶点数同阶。

**与原文核对要点** 对照实现检查起点与邻居的入队标记、队空停止；同层次序可变；无向邻接表每边扫描 2 次。

### 数据结构 · 排序（2 篇）

#### 快速排序的基准划分

- **编号** `expansion-ds-sort-quicksort`
- **原文定位** 11.5 开头的哨兵划分及「算法流程」「算法特性」（作者 靳宇栋（krahets）与《Hello 算法》贡献者）。[查看原文](https://github.com/krahets/hello-algo/blob/e6bd76fb753374929829a9cfb1d330d4c85ad82e/docs/chapter_sorting/quick_sort.md)
- **原文版本** `git-blob-3ba71abfaaf967cbe29cec2fc207b9f149f47967`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://creativecommons.org/licenses/by-nc-sa/4.0/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

快速排序先选出 1 个基准数，再重新排列当前区间。划分结束后，基准左边的元素不大于它，右边的元素不小于它，左右 2 边此时各自仍可能无序。接下来独立处理基准左右的子区间，只剩 1 个元素或没有元素时就结束。划分时会交换元素，最后把基准放到分界处的 1 次交换就可能改变相等元素的先后位置，所以原文给出的实现不保证排序稳定。若各层划分较均衡，递归层数随元素个数的对数增长，每层合计处理的元素数与原数组长度同阶。若每次只有 1 边有元素且只少掉 1 个基准，递归层数会随数组长度线性增长，总比较工作量可达到平方量级。

**与原文核对要点** 左右界允许等于基准；划分后只递归两侧；极端复杂度以反复产生空边为条件；稳定性指书中交换实现。

#### 归并排序如何合并两个有序区间

- **编号** `expansion-ds-sort-mergesort`
- **原文定位** 11.6「算法流程」「算法特性」（作者 靳宇栋（krahets）与《Hello 算法》贡献者）。[查看原文](https://github.com/krahets/hello-algo/blob/e6bd76fb753374929829a9cfb1d330d4c85ad82e/docs/chapter_sorting/merge_sort.md)
- **原文版本** `git-blob-ae8254dc19cd423cd9c8958a21b7781051a469ed`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://creativecommons.org/licenses/by-nc-sa/4.0/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

数组版归并排序先把待排序区间从中间分成左右 2 段，递归处理到每段只剩 1 个元素，再从下往上归并。当左右 2 段都已有序时，各用 1 个指针指向下一项，比较这 2 项并把较小的写入临时数组，然后推进对应指针。1 段先用完，就顺序接上另 1 段剩下的元素。遇到相等键时，先收左段中的元素，可以保留这些元素在原数组中的相对次序。合并结束再把临时结果放回当前区间。整个数组在同一递归层上合并的总工作量与元素数同阶，二分产生对数级层数，所以总时间是线性对数量级。这一数组实现还需要线性大小的辅助空间。

**与原文核对要点** 核对合并前 2 段有序、相等键先左；仅讨论数组实现的稳定性与线性辅助空间。

### 计算机组成原理 · 指令系统（2 篇）

#### Beta 指令格式中的操作码、寄存器和立即数

- **编号** `expansion-co-isa-format`
- **原文定位** 9.1.1「Beta ALU Instructions」「Beta ALU Instructions with Constant」（作者 Chris Terman / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-004-computation-structures-spring-2017/pages/c9/c9s1/)
- **原文版本** `sha256-c637d80a03aaa9f144af20fc5fe5df9a61d78b019822aa78eb3c6a32b9dc599a`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

Beta 的 2 种指令格式都占 32 位。以算术逻辑操作为例，最高端的 6 位是操作码，用于区分运算及所用的格式。2 个操作数都来自寄存器时，用 3 个各 5 位的编号分别指定 2 个源寄存器和 1 个目的寄存器。带立即数的格式仍然保留目的寄存器编号和第 1 个源寄存器编号，改用低 16 位保存第 2 个操作数。这个常量采用补码，能直接写入的范围是 -32768～32767。参与 32 位运算前，要将立即数的最高位复制到新增加的高 16 位，原来的低 16 位保持原样。解题时可以先判断第 2 个操作数的来源，再解释怎样读取这一段编码。

**与原文核对要点** 核对 2 种格式均为 32 位，操作码 6 位、寄存器编号 5 位，16 位补码立即数范围为 -32768～32767。适用范围为 Beta。

#### Beta 装载和存储指令怎样计算有效地址

- **编号** `expansion-co-isa-effective-address`
- **原文定位** 9.1.1「Beta Load and Store Instructions」「Using LD and ST」（作者 Chris Terman / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-004-computation-structures-spring-2017/pages/c9/c9s1/)
- **原文版本** `sha256-c637d80a03aaa9f144af20fc5fe5df9a61d78b019822aa78eb3c6a32b9dc599a`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

在 Beta 的装载与存储指令中，指令里的寄存器编号先用来选中 1 个基址寄存器，再读取该寄存器中的值。随后把指令低 16 位的有符号常量扩展到 32 位，与基址相加，所得结果作为发往内存的字节地址。偏移为负时，符号扩展使它参加加法时仍表示负数。2 条指令共用这个有效地址计算方法。装载把该地址上的数据交给指令指定的数据寄存器，存储从同一字段选出的寄存器取数据，再将数据写往该地址。做题时可先写出基址与偏移的和，再按装载或存储确定数据从哪里来、到哪里去。

**与原文核对要点** 核对 2 条指令的字节地址公式，16 位常量符号扩展到 32 位后再加基址。装载写 Rc，存储读 Rc。

### 计算机组成原理 · 总线（2 篇）

#### 总线地址与数据分时复用

- **编号** `expansion-co-bus-multiplexing`
- **原文定位** 第20讲，第5页，幻灯片13–14「Multiplexed Bus」（作者 MIT 6.004 课程团队 / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-004-computation-structures-spring-2009/726c2f408a9e086ecfcd14b65211676f_MIT6_004s09_lec20.pdf#page=5)
- **原文版本** `sha256-69eb265086f12845ad8281b4e97fb5c4dacdee3a5b633149ab70404ae53e6ce4`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

分时复用总线把地址和数据安排到不同的时段，让两者使用同一组物理连线。以讲义中的同步总线为例，写事务由主模块先驱动地址和写命令，再在共享线上驱动要写入的数据，从模块在结束时给出状态。读事务起初也是主模块驱动地址，但返回的数据要由从模块驱动，因此地址发送后，总线需要留出 1 个周期切换收发方向。如果从模块来不及返回数据，可以延后发出完成信号，让主模块继续等候。在分析这类时序图时，先标出地址阶段和数据阶段，再看各阶段由哪个模块驱动线路。转向周期用来切换驱动方，额外的等待周期则来自从模块尚未完成操作。

**与原文核对要点** 按幻灯片 13、14 对比读写的驱动方；1 个转向周期属于讲义实例；等待来自完成信号推迟。

#### 总线仲裁的链式授予与优先顺序

- **编号** `expansion-co-bus-arbitration`
- **原文定位** 第20讲，第5页，幻灯片15「Bus Arbitration: Multiple Bus Masters」（作者 MIT 6.004 课程团队 / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-004-computation-structures-spring-2009/726c2f408a9e086ecfcd14b65211676f_MIT6_004s09_lec20.pdf#page=5)
- **原文版本** `sha256-69eb265086f12845ad8281b4e97fb5c4dacdee3a5b633149ab70404ae53e6ce4`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

多个主模块要使用同一条总线发起事务时，需要先决定由谁获得使用权。链式仲裁用请求线提出请求，再沿模块的连接顺序传递授予信号。每个模块收到上 1 级送来的授予后，根据自己是否正在请求，决定取得使用权还是把授予传给下 1 级。因此，2 个模块同时等待时，位于授予链前端的请求者会先获准，后面的请求者要等下一次机会。这个例子把模块在链上的位置变成了优先次序。评价这种总线仲裁时，可考虑请求情况相近的模块能否公平地分享总线，单个请求要等多久才会获准，以及模块增多后授予路径和仲裁开销怎样变化。

**与原文核对要点** 核对请求线与 Grant In/Out 的方向，按图推演同时请求的结果；公平性、等待上界和扩展性是评估维度。

### 操作系统 · 文件管理（2 篇）

#### 文件目录项、inode 与硬链接

- **编号** `expansion-os-file-inode-links`
- **原文定位** 第9讲第1–2页「implications of the API」「directory contents」（作者 MIT 6.828 课程团队 / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-828-operating-system-engineering-fall-2012/d5f27426148804c23010be61a49667d7_MIT6_828F12_lec9_notes.pdf#page=2)
- **原文版本** `sha256-3b44a5f24f3100f006a0473bf6cc5841a9803f729ca5264378a7b8386fd3a0d3`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

以 xv6 的文件系统为例，目录项保存 1 个文件名以及对应的索引节点编号。若给同一个文件增加 1 个硬链接，2 个目录项可以有不同的名字，但都指向同一个索引节点。文件的大小等信息集中在这个节点中，2 个名称访问的仍是同一个文件。程序已经打开文件时，文件描述符所引用的对象也不会因为目录项被删除而立刻消失。文件系统判断什么时候可以回收，需要同时考虑还有没有目录项指向它，以及打开的引用是否都已释放。做题时可把目录项、打开引用和索引节点画成 3 种对象，分别标出删除 1 个名字与关闭 1 次打开操作会去掉哪条引用。

**与原文核对要点** 核对目录项存名字与编号；硬链接增加名称；最后 1 个目录链接和打开引用都消失后才可回收。

#### 文件管理的空闲块位示图

- **编号** `expansion-os-file-block-bitmap`
- **原文定位** 第9讲第2页「on-disk layout」，第3页「how does xv6 write data to a file?」（作者 MIT 6.828 课程团队 / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-828-operating-system-engineering-fall-2012/d5f27426148804c23010be61a49667d7_MIT6_828F12_lec9_notes.pdf#page=2)
- **原文版本** `sha256-3b44a5f24f3100f006a0473bf6cc5841a9803f729ca5264378a7b8386fd3a0d3`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

在 xv6 的磁盘布局中，文件系统把数据块的使用状态集中存放在位示图中。每个受管理的块对应 1 个状态位，本例用 0 标记空闲，用 1 标记已占用。写入文件需要新的块时，先在位示图中寻找空闲位置，由位置确定可以分配的块，并把相应位改成占用。文件系统还要把已分配的块记入文件自己的索引信息。位示图的职责是回答哪些块可用，索引信息的职责是回答某个文件从哪些块读取内容。删除文件后，已不再使用的块可以回到空闲集合。读磁盘布局图时，可把保存位示图的区域和保存文件内容的区域分开，再跟踪分配前后改变的是哪一位。

**与原文核对要点** 核对 xv6 中 0 表示空闲、1 表示占用；分配路径包含位图与文件索引 2 次不同更新。

### 操作系统 · 输入输出管理（3 篇）

#### 机械磁盘调度为何调整请求顺序

- **编号** `expansion-os-io-disk-scheduling`
- **原文定位** 第7讲大纲第7项「Disk Throughput」相关说明与第9项「Concurrency/Scheduling」（作者 MIT 6.033 课程团队 / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-033-computer-system-engineering-spring-2018/pages/week-4/lecture-7-outline/)
- **原文版本** `sha256-cfd8a20c996ab43e120b7ca2023bd5774d7855af87b4974115a5a2f919678341`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

机械磁盘接到多个读请求时，处理顺序会影响磁头在不同磁道之间移动的开销。直接按到达次序处理，可能使磁头在相隔较远的磁道之间来回移动。讲义举出 5 个并发发出的读请求，用按磁道排列后依次处理来对比逐个按原顺序寻道。多个请求同时待处理时，按位置重排可以减少来回寻道，有机会提高单位时间完成的读请求数量。但重排也会让原本先到达的某些请求等得更久，吞吐量的改善不能直接说明每个请求的等待都缩短。分析这类磁盘调度题时，先确定给出的顺序是请求到达顺序还是磁道访问顺序，再分别比较磁头移动与请求等待。

**与原文核对要点** 核对第 9 项的 5 个并发读请求，以及按磁道排序与公平性的取舍。例子给出扇区号，磁道距离未提供。

#### 磁盘调度的 FCFS、SSTF、SCAN 与 C-SCAN

- **编号** `expansion-os-io-disk-scheduling-policies`
- **原文定位** 第 37 章 §37.5，第 10–11 页，以及第 16 页 Homework（Simulation）第 4 题（作者 Remzi H. Arpaci-Dusseau、Andrea C. Arpaci-Dusseau）。[查看原文](https://pages.cs.wisc.edu/~remzi/OSTEP/file-disks.pdf)
- **原文版本** `sha256-8bebaab15858c28b7d70c72d97d685103714f423b4581b2e0d5fbb1671764e2b`，获取于 2026-12-01。
- **许可** 作者免费公开，未采用开放许可；仅依据原文自行撰写中文摘要，不复制原文

机械磁盘有多个待处理请求时，FCFS（先来先服务，亦称 FIFO）按请求到达顺序处理。相邻到达的请求可能分布在相距较远的磁道，按到达顺序处理会增加寻道开销。SSTF（最短寻道时间优先）每次从当前磁头位置出发，选择所在磁道最近的请求。如果近处持续有新请求，远处的请求可能一直等不到服务。SCAN（扫描）沿当前方向依次服务沿途请求，到达磁盘端点后掉头，反向行程也服务。C-SCAN（循环扫描）只在固定方向服务，到达端点后回到另一端，回程不服务。因而 SCAN 的往返会让中间磁道相对受益，C-SCAN 可使内外侧磁道的服务机会更均衡。比较调度次序时，需要同时看请求的到达顺序、磁头当前位置及扫描方向。

**与原文核对要点** 第 10–11 页对照 SSTF 按最近磁道选择与远处请求饥饿的条件，再比较 SCAN 往返服务与 C-SCAN 单向服务及回程。第 16 页习题第 4 题比较 FIFO 与 SSTF，FIFO 的队尾入队、队首取出也可对照 MIT 6.828 的 xv6 讲义第 4 页。[MIT 6.828 讲义](https://ocw.mit.edu/courses/6-828-operating-system-engineering-fall-2012/d5f27426148804c23010be61a49667d7_MIT6_828F12_lec9_notes.pdf#page=4)

#### 键盘设备的中断与内核输入缓冲

- **编号** `expansion-os-io-keyboard-buffer`
- **原文定位** 18.1.1「Asynchronous I/O Handling」「Interrupt-based Asynch I/O」（作者 Chris Terman / MIT OpenCourseWare）。[查看原文](https://ocw.mit.edu/courses/6-004-computation-structures-spring-2017/pages/c18/c18s1/)
- **原文版本** `sha256-d77c249c684e737da3b45c4f6e83e31a2511ca8eec160113f807693236936746`，获取于 2026-12-01。
- **许可** CC BY-NC-SA 4.0；[许可条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)；保留原作者署名，以相同许可提供自行撰写的中文摘要。

在讲义的键盘输入例子中，用户按键后，由键盘向处理器发出中断请求。内核的中断处理程序读取字符，把它放进接收键盘输入的进程所对应的内核缓冲区，然后结束本次中断处理。用户程序稍后用读键系统调用取走缓冲中的下一个字符，因此程序取得字符的时刻可以晚于设备发出通知的时刻。字符缓冲区容量有限。如果缓冲区已经满了，讲义倾向保留先前积累的字符，丢弃新的字符并给用户提示。这个缓冲区在设备事件和程序读取之间保存暂时未消费的字符，而设备中断负责通知内核有新事件，两者承担不同的工作。

**与原文核对要点** 核对按键引发中断、内核缓冲及 ReadKey 读取顺序；满缓冲处理是讲义所举选择。

### 计算机网络 · 物理层（2 篇）

#### 曼彻斯特编码如何恢复时钟

- **编号** `expansion-net-phy-manchester`
- **原文定位** §2.2「Encoding」，NRZ、Manchester 及码元速率段落（作者 Larry Peterson、Bruce Davie 与 Systems Approach 贡献者）。[查看原文](https://github.com/SystemsApproach/book/blob/ed40b37e5e5845ddc22671c231b57764753fb213/direct/encoding.rst)
- **原文版本** `git-blob-e50139b2a234c369d03d9abaac90cf149f8cda89`，获取于 2026-12-01。
- **许可** CC BY 4.0；[许可条款](https://creativecommons.org/licenses/by/4.0/)；保留原作者署名，依据原文自行撰写的中文摘要。

用不归零编码直接把 1 和 0分别表示成 2 个电平时，连续的相同比特会让线路电平保持不变。接收方若依靠信号跳变来校准采样时刻，这段缺少跳变的时间就可能让时钟逐渐偏离。曼彻斯特编码把每个比特周期分成 2 个半段，在周期中间安排 1 次跳变，跳变方向表示比特值。按本书的约定，0 在中点由低变高，1 由高变低。接收方可以利用这个跳变识别比特和恢复时钟。按教材采用的信号速率口径，每个比特需要 2 个信号间隔，因而数据比特率为波特率的 1/2。读题时先确定题面采用哪种方向约定，再解释跳变的作用。

**与原文核对要点** 采用该书的 0 低到高、1 高到低约定。按教材口径，每比特中段有 1 次跳变，比特率为波特率的 1/2。

#### 传输介质如何承载信号

- **编号** `expansion-net-phy-media`
- **原文定位** §2.1「Technology Landscape」，传输介质分类、波长与调制段落（作者 Larry Peterson、Bruce Davie 与 Systems Approach 贡献者）。[查看原文](https://github.com/SystemsApproach/book/blob/ed40b37e5e5845ddc22671c231b57764753fb213/direct/perspective.rst)
- **原文版本** `git-blob-260a932b19182731a716e3becd548ec24d8b1cc5`，获取于 2026-12-01。
- **许可** CC BY 4.0；[许可条款](https://creativecommons.org/licenses/by/4.0/)；保留原作者署名，依据原文自行撰写的中文摘要。

网络传输介质提供信号传播的路径。铜线链路有双绞线和同轴电缆等形式，可用于某些以太网接入或有线连接。光纤既可用于光纤到户，也可作为互联网骨干网的长距离链路。无线链路则让电磁信号在自由空间传播。实际发送的是随时间变化的物理信号，接收端再根据可分辨的变化还原比特。1 种理解方法是先看调制怎样利用振幅、频率或相位承载信息，再看编码如何把 2 进制数据映射到可区分的信号。对某个确定的传播环境，波长等于信号的传播速度除以频率。比较不同链路时，介质种类与选用的信号表示方法需要分别说明。

**与原文核对要点** 核对铜线、光纤、自由空间的分类和所举用途；波长公式中的速度随介质变化；调制与编码按原文层次说明。

### 计算机网络 · 数据链路层（2 篇）

#### CRC 循环冗余校验的模二除法

- **编号** `expansion-net-link-crc`
- **原文定位** §2.4 的「Cyclic Redundancy Check」，生成多项式及除法例图（作者 Larry Peterson、Bruce Davie 与 Systems Approach 贡献者）。[查看原文](https://github.com/SystemsApproach/book/blob/ed40b37e5e5845ddc22671c231b57764753fb213/direct/error.rst)
- **原文版本** `git-blob-527ffbe50ffc044e0e669e460de516d8853bfc73`，获取于 2026-12-01。
- **许可** CC BY 4.0；[许可条款](https://creativecommons.org/licenses/by/4.0/)；保留原作者署名，依据原文自行撰写的中文摘要。

循环冗余校验把比特串看成系数只有 0 和 1的多项式。发送方和接收方先约定同一个生成多项式。若生成多项式的次数是 k，就在原消息后补上 k 个 0，再用生成多项式做模 2 长除法。每步消去最高项时用按位异或运算，求得的余数按约定宽度写到消息尾部。这样生成的发送码字可以被生成多项式整除。接收方对整个收到的码字做同样的除法，余数非 0 即可检出错误。如果错误形成的多项式本身也能被生成多项式整除，即使接收端余数为 0，错误仍可能漏检。练习时可分开写清补 0 位置、余数宽度和接收方参加除法的全部比特。

**与原文核对要点** 生成多项式次数为 k 时补 k 个 0 并携带 k 位校验。收发用同一除数，非 0 余数可判错，余数为 0 仍可能漏检。

#### 共享以太网 CSMA/CD 与最小帧长

- **编号** `expansion-net-link-ethernet-collision`
- **原文定位** §2.6 开头的经典共享适用范围与 §2.6.2「Access Protocol」发送算法（作者 Larry Peterson、Bruce Davie 与 Systems Approach 贡献者）。[查看原文](https://github.com/SystemsApproach/book/blob/ed40b37e5e5845ddc22671c231b57764753fb213/direct/ethernet.rst)
- **原文版本** `git-blob-300dee091a6d420c2a22d50928b6ddda037892fa`，获取于 2026-12-01。
- **许可** CC BY 4.0；[许可条款](https://creativecommons.org/licenses/by/4.0/)；保留原作者署名，依据原文自行撰写的中文摘要。

经典共享以太网中，各站先监听线路是否空闲。即使 2 个站都判断线路空闲，信号从 1 个站传播到另 1 个站也需要时间，因此 2 站仍可能各自开始发送，造成冲突。发送站会在发送期间检测冲突，检测到后先发出干扰序列，再停止当前发送。若 2 站位于共享网络的 2 端，近端要等到冲突信息传回来，才能发现本次发送失败。因此要给帧规定最小长度，使发送站在最坏情况下仍有时间发现冲突。教材给出的经典以太网例子中，最小帧为 64 字节，由 14 字节首部、46 字节数据和 4 字节校验组成。这是经典共享链路的分析前提。

**与原文核对要点** 核对发送期间检测、干扰序列在停止前；最小 64 字节＝14 字节首部＋46 字节数据＋4 字节校验；不把共享示例推广到现代交换链路。

### 计算机网络 · 网络层（2 篇）

#### IPv4 分片偏移、DF 与 MF 标志

- **编号** `expansion-net-ip-fragmentation`
- **原文定位** RFC 791 §§3.1–3.2，首部字段及 Fragmentation and Reassembly（作者 Jon Postel（编））。[查看原文](https://www.rfc-editor.org/rfc/rfc791.html#section-3.1)
- **原文版本** `RFC 791（1981-09）`，获取于 2026-12-01。
- **许可** IETF Trust Legal Provisions；[许可条款](https://trustee.ietf.org/documents/trust-legal-provisions/)；依据 RFC 原文自行撰写的中文事实摘要。

当原数据报放不进下一段网络允许的长度时，若允许 IPv4 分片，可以将数据切成若干段发送。分片偏移给出该片数据在原数据报数据部分中的位置，单位是 8 字节，计数从 0 起。切分发生在 8 字节边界，所以除最后 1 片外，各片的数据部分以 8 字节为整倍数。MF 标志用于标识后面是否还有片，最后 1 片把它清 0。若 DF 标志置位，则不能做 IPv4 分片。目的端可用标识字段，连同源地址、目的地址和协议字段区分需要合并的各片，再用偏移将数据放回正确的位置。看首部时应分别判断是否允许切分、该片处在何处以及是否还会有后续分片。

**与原文核对要点** 核对偏移单位为 8 字节且从 0 起；末片 MF=0；DF=1 禁止分片；重组键包含地址、协议、标识。

#### IPv4 路由选择的最长前缀匹配

- **编号** `expansion-net-ip-longest-prefix`
- **原文定位** RFC 1812 §5.2.4.3「Next Hop Address」，Basic Match 与 Longest Match（作者 Fred Baker（编））。[查看原文](https://www.rfc-editor.org/rfc/rfc1812.html#section-5.2.4.3)
- **原文版本** `RFC 1812（1995-06）`，获取于 2026-12-01。
- **许可** IETF Trust Legal Provisions；[许可条款](https://trustee.ietf.org/documents/trust-legal-provisions/)；依据 RFC 原文自行撰写的中文事实摘要。

路由器为 IPv4 数据报选择下一跳时，可以先用目的地址筛选路由表。对每项路由，取该路由规定的前缀长度，比较路由前缀与目的地址的相应高位。1 项路由只有这些位全部相同才进入候选。若保留的候选覆盖范围有交叠，再取前缀最长的那些路由，因为它们对目的地址限定了更多的位。比如目的地址是 10.0.4.9，同时匹配 10.0.0.0/8 和 10.0.4.0/24，就保留后者；即使另有 1 个更长的前缀，如果高位对不上，也应在第 1 步排除。在这一步仍有多条同样长的路由时，最长前缀规则本身还没有决定唯一的下一跳，仍需继续应用后续的选路规则。

**与原文核对要点** 先做基本匹配再比较前缀长度；同长度可能留下多个候选；地址示例是按标准规则自拟。

### 计算机网络 · 应用层（2 篇）

#### DNS 递归查询与非递归应答

- **编号** `expansion-net-app-dns-recursion`
- **原文定位** RFC 1034 §4.3.1「Queries and responses」（作者 Paul Mockapetris）。[查看原文](https://www.rfc-editor.org/rfc/rfc1034.html#section-4.3.1)
- **原文版本** `RFC 1034（1987-11）`，获取于 2026-12-01。
- **许可** IETF Trust Legal Provisions；[许可条款](https://trustee.ietf.org/documents/trust-legal-provisions/)；依据 RFC 原文自行撰写的中文事实摘要。

DNS 请求者可以把递归查询交给愿意代查的名字服务器。双方采用递归方式时，服务器负责把查询处理到可返回的结果，可能是所求答案、名称不存在或暂时错误。若使用非递归方式，服务器可以用本地资料回答，也可能返回转介，指向负责更接近目标名称的区域的名字服务器，由请求者决定怎样继续查询。DNS 报文中的 RD 位表达本次查询是否希望递归，RA 位表达回复方对该客户端是否提供递归服务。RA 单独置位只说明服务可用，并不表示本次已经用了递归。标准给出的检查方法是看回复中 RD 与 RA 是否同时置位。区分 2 种方式时，关注的是由谁继续追踪转介。

**与原文核对要点** 对照 §4.3.1 的应答类型；递归需客户端请求且服务器愿意提供；单独置位的 RA 只表示可用。

#### HTTP 请求方法的幂等性

- **编号** `expansion-net-app-http-idempotence`
- **原文定位** RFC 9110 §§9.2.1–9.2.2「Safe Methods」「Idempotent Methods」（作者 Roy T. Fielding、Mark Nottingham、Julian Reschke（编））。[查看原文](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2)
- **原文版本** `RFC 9110（2022-06）`，获取于 2026-12-01。
- **许可** IETF Trust Legal Provisions；[许可条款](https://trustee.ietf.org/documents/trust-legal-provisions/)；依据 RFC 原文自行撰写的中文事实摘要。

判断 1 个 HTTP 方法是否幂等，要比较 1 次请求与多次相同请求对服务器所要求的预期效果。效果相同的方法是幂等的。规范把安全方法以及 PUT、DELETE 列入这一类。例如同一个 PUT 请求在连接断开前可能已经执行，却未能把响应交给客户端。客户端重连并重复同一请求，仍然要求服务器达到原来的目标效果。即使每次返回的响应有所差别，或者服务器为每次请求分别写日志，方法的幂等性也可以成立。对于非幂等请求，客户端通常不应自动重试，除非能确认实际请求语义具有幂等性，或能确认原请求从未生效。判断时应把请求预期效果与附带的记录区分开。

**与原文核对要点** 核对安全方法、PUT、DELETE 的归类；限定预期效果，响应可以不同；核对非幂等请求自动重试的 2 个条件。

## 批准后构建语料与导入学习资料

1. OSTEP 条目须先确认使用权限。将 [草稿 JSON](drafts.json) 中用户明确批准的条目复制出来，逐条将 `reviewStatus` 改为 `verified`，保存到 `kaoyan-agent/knowledge/reviewed-knowledge-expansion-20261201.json`。如某章批准不足 2 篇，该章仍待补齐。
2. 将当前已审核、已包含内置概念的语料用作 `--base`，以显式 `--concepts` 追加批准版。可以重复传入 `--concepts` 合并不同文件，输入之间和基础语料之间都禁止同 ID。省略该参数时沿用内置概念刷新行为，同 ID 的内置历史条目可被刷新，以兼容既有基线与重建。

```bash
base="/实际路径/当前已审核语料.json"
approved="kaoyan-agent/knowledge/reviewed-knowledge-expansion-20261201.json"
release_dir=".cache/knowledge-expansion-20261201/releases"
python=".cache/mcp-pdf-venv/bin/python"
"$python" scripts/build-reviewed-concept-corpus.py \
  --base "$base" --out-dir "$release_dir" --concepts "$approved"
```

3. 把构建脚本输出的语料路径填入下列评测命令。报告路径须为新路径。若日常环境采用 Qdrant 或 hybrid，批准切换前需要按 [RAG 契约](../../docs/rag.md#资料与索引) 构建对应索引。

```bash
.cache/mcp-pdf-venv/bin/python scripts/eval-quality.py \
  --cases scripts/fixtures/knowledge-expansion-cases.json \
  --data "/实际路径/批准后构建的语料.json" --output "/实际路径/新评测报告.json"
```

4. 对同一批准清单运行只读预览，核对待插入清单、按标题和科目跳过的条目，以及 `manifestSha256`。隔离预演会备份本机库并随机创建独立恢复库，检查旧行、非目标表及重复执行结果。正式写入须另行获得授权，使用下述显式模式并填写预览报告中的完整文件 SHA-256。导入资料为 `PUBLISHED`，来源、定位、版本、日期和许可均进入正文页脚。匹配已有标题和科目时原记录继续保留，包括已有未发布记录，须在预览时核对跳过项。

```bash
"$python" scripts/import-knowledge-documents.py --manifest "$approved"
"$python" scripts/import-knowledge-documents.py --manifest "$approved" --rehearse
# 仅在另行授权正式写入后使用
"$python" scripts/import-knowledge-documents.py --manifest "$approved" \
  --apply --expected-sha "<预览报告中的完整 manifestSha256>"
```

## 本轮修改与验证

- [草稿 JSON](drafts.json) 将原 19 篇正文中的明确数值改用阿拉伯数字。《键盘设备的中断与内核输入缓冲》没有需改写的明确数值。新增《磁盘调度的 FCFS、SSTF、SCAN 与 C-SCAN》，并将全文、来源和核对要点同步到本报告。
- 初稿已交付的 [语料构建脚本](../../scripts/build-reviewed-concept-corpus.py) 支持可重复的 `--concepts`，校验输入领域、审核状态和 ID 冲突。
- 初稿已交付的 [学习资料导入脚本](../../scripts/import-knowledge-documents.py) 复用现有文档映射、本机 MySQL 连接和备份助手。
- [检索回归案例](../../scripts/fixtures/knowledge-expansion-cases.json) 新增磁盘调度对比题，共 11 例。[测试脚本](../../scripts/tests/test_knowledge_expansion.py) 新增数字写法检查，正文长度核对计入阿拉伯数字和中文标点。

| 实际执行命令 | 结果 |
| --- | --- |
| `.cache/mcp-pdf-venv/bin/python -m pytest -q scripts/tests/test_knowledge_expansion.py` | 11 通过，新增正文数值写法检查。 |
| `.cache/mcp-pdf-venv/bin/python -m pytest -q scripts/tests` | 一次全量，147 通过，7 个子测试通过，1 条 Pydantic 弃用提示。 |
| `git diff --check` | 通过。 |

pytest 设置了 `PYTHONDONTWRITEBYTECODE=1` 和 `PYTEST_ADDOPTS="-p no:cacheprovider"`，减少工作区缓存写入。原文通过 `curl -fsSL --max-time 25` 获取，PDF 用 `pdftotext -layout` 提取，另用 `pdftoppm` 核对总线时序图和授予方向。逐条检查了快照哈希或 RFC 锚点。本轮新增的原文快照文件为 `.cache/knowledge-expansion-20261201/ostep-file-disks.pdf`。直接调用 `grounding.py` 的 `numbers_supported` 核对 6 组示例，覆盖 Beta 位宽和立即数范围、以太网帧长、IPv4 分片和最长前缀、CRC 补 0。6 组均通过，错误的 65 字节帧长被拒绝。初稿的 Agent `reviewed_release` 验证 2 项通过，本轮按指定范围运行脚本测试。

### 离线检索结果

在系统临时目录把 21 篇草稿复制为测试夹具并临时标成 `verified`，以当前语料 `reviewed-concept-corpus-e7428ea45d6cc930.json` 为基础。构建后总记录从 1985 增至 2006，知识文档从 19 增至 40。临时夹具和语料已随临时目录清理。

```bash
.cache/mcp-pdf-venv/bin/python scripts/build-reviewed-concept-corpus.py \
  --base "$base" --out-dir "$temp" --concepts "$temp/test-fixture.json"
for backend in lexical bm25; do
  .cache/mcp-pdf-venv/bin/python scripts/eval-quality.py \
    --cases scripts/fixtures/knowledge-expansion-cases.json \
    --data "$corpus" --backend "$backend" --output "$temp/$backend.json"
done
```

本轮 lexical 和 BM25 均通过 11/11，引用命中率均为 100%。新增磁盘调度题命中 OSTEP 草稿，原磁盘调度题继续命中 MIT OCW 草稿。离线评测使用规则摘要，模型引用支持度检查计数为 0。初稿曾暴露归并排序问句逗号导致主题丢失的问题，本轮沿用此前重写的完整问句。

| 案例 | lexical 引用 | BM25 引用 |
| --- | --- | --- |
| `qa-expansion-graph` | `expansion-ds-graph-traversal#0` | `expansion-ds-graph-traversal#0` |
| `qa-expansion-sorting` | `expansion-ds-sort-mergesort#0` | `expansion-ds-sort-mergesort#0` |
| `qa-expansion-instruction-set` | `expansion-co-isa-effective-address#0` | `expansion-co-isa-effective-address#0` |
| `qa-expansion-bus` | `expansion-co-bus-arbitration#0` | `expansion-co-bus-arbitration#0` |
| `qa-expansion-file-management` | `expansion-os-file-inode-links#0` | `expansion-os-file-inode-links#0` |
| `qa-expansion-io-management` | `expansion-os-io-disk-scheduling#0` | `expansion-os-io-disk-scheduling#0` |
| `qa-expansion-disk-scheduling-policies` | `expansion-os-io-disk-scheduling-policies#0` | `expansion-os-io-disk-scheduling-policies#0` |
| `qa-expansion-physical-layer` | `expansion-net-phy-manchester#0` | `expansion-net-phy-manchester#0` |
| `qa-expansion-data-link` | `expansion-net-link-crc#0` | `expansion-net-link-crc#0` |
| `qa-expansion-network-layer` | `expansion-net-ip-fragmentation#0` | `expansion-net-ip-fragmentation#0` |
| `qa-expansion-application-layer` | `expansion-net-app-dns-recursion#0` | `expansion-net-app-dns-recursion#0` |

## 待完成

待用户逐篇审阅，并确认 OSTEP 草稿的使用权限，再按获批条目生成批准版和执行正式构建。真实 MySQL 只读预览、隔离预演和导入，以及真实模型、向量索引、学习资料页联调及部署均未运行。本轮未发布或写入 `kaoyan_dev`，未执行实际的 `--apply` 命令。
