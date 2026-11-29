# AI Research Atlas — Data Pipeline V0.2.0

本版保留原有 29 个研究领域与 12 个科研贡献类型，改进检索、分层历史采集、候选相关性过滤、语义分类、贡献与研究信号抽取、版本候选检测、质量审计。它是候选文献索引，不是经过人工审核的完整论文数据库。

## Windows 安装（已有 V0.1）

1. GitHub Desktop 切换 `main`，Fetch / Pull，确认没有未提交的更改。
2. 在 Anaconda Prompt 进入本地仓库：从 GitHub Desktop 的 Show in Explorer 复制路径，运行 `cd /d "实际仓库路径"`。
3. 解压 V0.2 ZIP。输入 `python `，把解压后的 `install_upgrade.py` 拖到命令行，再输入 ` .`（空格加句号）。回车。
4. 安装器校验 V0.1 文件哈希（忽略 CRLF/LF 差异），仅替换明确列出的文件，遇到本地改动停止。不会动原有首页、分类数据、已发布数据或其他网站文件。GitHub Desktop 检查 Changes，Commit，Push origin。
5. 现有 `OPENALEX_API_KEY` Secret 不需重建。不要把 API Key 写进代码。

## 第一次运行

GitHub → Actions → Atlas literature pipeline → Run workflow：

- Branch: `main`
- mode: `historical`
- since: `2024-01-01`
- until: `2025-12-31`
- per_field: `20`
- classifier: `hybrid`
- openreview: false

OpenAlex 的候选上限为 29×2×20=1160 条；另有每年 100 条 arXiv 候选记录。实际数量取决于检索结果、重叠、错误及筛选。该历史样本不是逐年完整数据库；OpenAlex 按相关性、arXiv 按该年近期顺序抽取，不能用于总体增长率推断。Hybrid 首次安装 PyTorch/Sentence Transformers 并下载公共模型，需要网络、CPU 和存储；若失败，可改 lexical 验证接口，但不要将两种方法的候选分数当作同一种校准指标。

每天的 schedule 默认 incremental（最近 7 天，重叠窗口）；只有用户手动发布到 data/research 的 V0.2 index 才会成为下一次的累积基线。尚未发布时每次任务都是独立的采集样本。V0.1 index 不会自动混入。可根据需要调整区间，单次最多 5 个历史日历年，单领域单窗口上限 200。暂时关闭自动发布，即使仓库已有 ATLAS_PUBLISH_TOKEN 也不会写入 main。

## 下载两个 artifacts

- `atlas-research-data-v02`：`index.json`、`graph.json`、`manifest.json`。只包含通过候选相关性门槛的论文。
- `atlas-quality-audit-v02`：`quality.json`、`source-report.json`、`quarantine.json`、`version-candidates.json`、`review-sample.csv`。

质量审计包不应放到网站。工作流成功不意味着来源都成功或候选标签准确。检查 error/partial、cap_reached、matches_reported、日期分布、审查样本。GitHub API 错误单独保留在主 manifest 中。抽样表包含三个相关性分层：accepted_candidate、review、rejected_candidate，每层随机最多 40 条；人工依据原文判断 human_relevance = yes/no，可填写 human_fields 和 human_contributions（分号分隔）。`python pipeline/evaluate_review.py review-sample.csv quality.json` 在完整填写后计算分层加权的候选池相关性精确率和召回率估计；它不估计全学术界召回率或领域/贡献分类准确率。

审核合格后再将三个主 JSON 文件放到仓库 `data/research/` 并 Commit/Push。先保留 V0.1 测试文件作为对照，不要用它做 V0.2 累积基线。

## 方法与限制

- OpenAlex `search.title_and_abstract` + 领域短语 OR + article/preprint/review 类型 + 日期窗口；仍可能检索到非 AI 或纯应用研究。
- 领域分类使用领域短语/主题的 TF-IDF 最大相似度；hybrid 将其与 all-MiniLM-L6-v2 语义向量结合。阈值与权重为初始启发式设定，不是训练后的概率，未校准。模型截断可能丢掉长摘要信息。相关性门槛独立检查标题、摘要、外部主题和核心 arXiv 分类；可能误拒边缘领域，故保留审核队列。
- 贡献识别是摘要句级 claim cue + target 规则，不是 LLM 全文抽取。八种研究信号（问题、缺口、方法、数学基础、结果、假设、局限、未来工作）只保存候选标记及证据偏移与 SHA-256，不产生未经证实的完整结论。原始摘要不会进入公开 JSON；偏移对应采集时的标准化摘要，原文变化可能导致无法直接复现。
- 相同标题与完整有序作者列表、近邻年份、冲突 DOI 的记录生成版本候选关系，不擅自合并。仍可能存在遗漏与误判。已有确切 ID 去重策略沿用 V0.1。
- GitHub 仓库关联来自论文元数据明确出现的 URL，不是产业采用的证明。图谱内部引用数量受语料覆盖限制。语义检索、向量数据库、开放问题全文证据、完整论文版本归并、自动发布属于后续工作。
- 新版默认 staging 输出，不直接修改已发布数据。保留旧数据文件需确保 V0.2 格式一致；升级或修改分类方法后不应把不同版本的分数作为同质样本。当前实现保留已有候选标签，不会自动重新下载旧摘要重分类。

## 本地验证

`python -m unittest discover -s tests -p "test_atlas_pipeline*.py"` （需安装 pipeline/requirements.txt）。

官方接口参考：https://help.openalex.org/api/searching/ 、https://help.openalex.org/api/authentication/ 、https://help.openalex.org/api/ 。注意 OpenAlex API 配额。代码包不包含 API 密钥、模型权重或真实论文正文。
