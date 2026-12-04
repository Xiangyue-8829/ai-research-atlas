# AI Research Atlas — V0.3.1 来源修复包

## 变更
保留 V0.3 的78个白名单（50个已配置）、29个领域及旧分类算法。本补丁专注首次14来源冒烟测试中出现的7个异常：
- PMLR (ICML/AISTATS/UAI/COLT)：官方列表论文标题与 `abs` 链接分开，旧代码把 `abs` 当成标题并过滤。新解析从论文容器寻找标题，必要时在详情页读取并验证；链接须匹配指定卷、域名和路径。
- ICLR、NeurIPS、PMLR 等：官方接口未达到样本上限时，尝试 DBLP 指定会议年度论文目录及备用域名；不是全库关键词检索。DBLP 证据明确标为目录来源，具体 track 尚未独立核实；拒绝显式 workshop/Findings/position 等非目标条目。不能以 arXiv 预印本作为正式发表证明。
- JMLR：OpenAlex 无结果时尝试 JMLR 官方年度卷及备用域名。年度卷不提供精确日期时，仅允许完整年份历史采集。
- 缺摘要记录：每次至多40条进行 OpenAlex 标题、第一作者、年份一致性核查；唯一匹配才补充摘要，不改变发表证明，不公开摘要。
- 对统计学基础期刊中低置信相关性记录保留待审核状态，不直接将其判断为无关。
- 来源覆盖质量门槛：适用的每个所选 venue-year 必须达到 per_venue 样本上限；未达到则工作流最终失败（仍上传已生成的审核文件），不得发布。已知无届次和滚动期刊采集中的会议为明确跳过。这个门槛是保守的冒烟测试，不是完整历史收录标准：若实际发表量低于上限也会标记不完整。
- V0.3.1 页面仅显示 live-api 且 coverage_gate.status=pass 的 V0.3.1 索引。保留人工审查和手动发布，不将57篇 V0.3 测试数据自动迁移。

## 安装
解压到桌面 `atlas-pipeline-v031`；GitHub Desktop 切换 main，Fetch/Pull，确认工作区干净。在 Anaconda Prompt：

```cmd
cd /d "%USERPROFILE%\Documents\GitHub\ai-research-atlas"
git status
python "%USERPROFILE%\Desktop\atlas-pipeline-v031\install_upgrade.py" .
```

安装器核对 V0.3 文件哈希（兼容 Windows 换行），有冲突会在复制前停止。Commit: `Fix venue acquisition and enforce coverage gate (V0.3.1)`，Push origin。

## 验收
Actions → Atlas literature pipeline → Run workflow，main 分支：

|参数|值|
|---|---|
|mode|historical|
|since|2025-01-01|
|until|2025-12-31|
|per_venue|10|
|venues|NeurIPS,ICML,ICLR,AISTATS,UAI,COLT,CVPR,ACL,EMNLP,JMLR,TPAMI,AOS,JRSSB,BA|
|classifier|hybrid|

下载 `atlas-research-data-v031` 和 `atlas-quality-audit-v031`。先核查 `coverage-gate.json` 的 status、expected_venue_windows、passed_venue_windows 和 failures，再检查 `source-report.json` 的 attempts、备用来源、发表证明及分类审核样本。验收目标14/14、每个来源10条采集候选（去重与相关性筛选前140条），不是要求最终收录140篇。通过人工审查后才把 index.json、graph.json、manifest.json 发布到 data/research/。若任务失败但审核 artifact 存在，请保留并检查，不要把暂存数据发布。

## 验证边界
本地25项离线单元/回归测试通过，包括旧版本16项及新增9项。外部官方页面及 DBLP 年度目录已通过公开网页核查，测试 HTML 为针对实际结构编写的模拟片段；当前运行环境不能直接请求外部 API，GitHub Actions 的真实 HTTP 接入尚待验证，不能保证外部接口永远可用。28个尚未接入的会议、历史全量覆盖、完整撤稿同步、标签准确率及语义检索不在本次修复范围。
