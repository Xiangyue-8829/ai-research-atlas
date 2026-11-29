# AI Research Atlas — Data Pipeline V0.3 (Venue-first)

## 严格准入 / strict publication venue policy

- `pipeline/venues.json` 是编辑白名单（78 个条目，其中 50 个启用：38 本期刊、12 个会议；其余 28 个待接入）。不是统一官方排名，也不承诺每个来源已经实际成功返回数据。
- 期刊：OpenAlex 按 ISSN 查询，逐条检查主发表来源的 ISSN、规范化刊名、journal 类型、publishedVersion、article/review、日期、非撤稿、非 paratext；不以 arXiv DOI 作为发表证明。严格名称核对可能漏收别名，先审核 source-report 再修正规则。期刊元数据不是对每篇论文独立的同行评审证明。
- 会议：PMLR 指定会议卷（ICML/AISTATS/UAI/COLT/ALT/CoRL，目前主要映射 2024–2025）、NeurIPS 官方论文集（2024/2025，2025 仅 main conference）、CVF 主会（CVPR/ICCV）、ACL Anthology 指定主会卷（ACL long/short、EMNLP main）、ICLR 官方 OpenReview 录用 venueid（2024 起）。不从普通 arXiv 搜索、workshop、Findings 或未录用投稿补充。早期年份须逐步补齐映射。NeurIPS 2024 的官方年度卷包含 Datasets and Benchmarks；2025 该 adapter 仅主会卷。会议按 edition year 而非线上发表日统计。
- 专门 AI 来源允许保留未分配研究领域的论文；交叉学科顶刊还须通过 V0.2 AI 相关性门槛。自动标签、贡献类型、开放问题仍是候选。不是对每篇论文科学质量的认证。
- 仅输出元数据与证据，不公开存储摘要/全文。会议记录缺少引用/机构时显示未知，不捏造。会议官方列表按稳定 URL 哈希截取，期刊按日期升序有上限，ICLR 按 API offset 截取；不是代表性总体样本。不会将 V0.2 数据自动迁移至 V0.3。

## 安装

1. 下载并解压到桌面 `atlas-pipeline-v03`。
2. GitHub Desktop 切换 `main`，Fetch/Pull，确认没有未提交修改。
3. Anaconda Prompt：

```cmd
cd /d "%USERPROFILE%\Documents\GitHub\ai-research-atlas"
git status
python "%USERPROFILE%\Desktop\atlas-pipeline-v03\install_upgrade.py" .
```

安装器先核对 V0.2 文件哈希（兼容 CRLF），遇到冲突不写入。成功后 GitHub Desktop 提交并 Push origin。现有 OPENALEX_API_KEY secret 沿用，无须暴露密钥。原 V0.2 `pipeline/build.py`、`pipeline/v02.py`、taxonomy 保留；工作流改用 `pipeline/venue_build.py`。

## 首次验证

Actions → Atlas literature pipeline → Run workflow → main：

|参数|值|
|---|---|
|mode|historical|
|since|2025-01-01|
|until|2025-12-31|
|per_venue|10|
|venues|NeurIPS,ICML,ICLR,AISTATS,UAI,COLT,CVPR,ACL,EMNLP,JMLR,TPAMI,AOS,JRSSB,BA|
|classifier|hybrid|

最多 140 条通过来源检查的候选记录（去重与相关性筛选前）；实际数量取决于来源。工作流只输出暂存数据和审核文件：`atlas-research-data-v03`、`atlas-quality-audit-v03`。请审核 source-report、quality、venue-registry、review-sample、quarantine、version-candidates 再手动发布三个 JSON 到 `data/research/`。不会自动发布。每天 incremental 仅采集期刊最近 7 天，已手动发布的 V0.3 索引才作为累计基线；会议通过历史整年运行更新。未发布的暂存数据不会自动累积。

## 参考接口

- OpenAlex: https://help.openalex.org/data/sources/ ; https://help.openalex.org/data/locations/ ; https://help.openalex.org/api/filtering/
- OpenReview: https://docs.openreview.net/how-to-guides/data-retrieval-and-modification/how-to-get-all-notes-for-submissions-reviews-rebuttals-etc
- PMLR: https://proceedings.mlr.press/
- NeurIPS: https://proceedings.neurips.cc/
- CVF: https://openaccess.thecvf.com/
- ACL Anthology: https://aclanthology.org/

## 已知限制

V0.3 首先解决来源准入，不是完整历史数据库或向量检索系统。官方站点 HTML 可能变化或限流；期刊 ISSN/名称需首次线上核对；缺摘要、元数据或解析失败须审查；历史覆盖、跨版本归并、撤稿持续同步、全量分页检查点、语义检索及更精确贡献抽取仍待完善。工作流的绿勾不等同于所有来源成功；必须查看 source-report。
