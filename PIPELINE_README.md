# AI Research Atlas — literature pipeline v0.1

这是可运行的增量数据管线，不是预先填充的论文数据库。保留现有 `ai_research_atlas_data_2026.json` 为研究分类的唯一来源，沿用 29 个领域 ID，不重写 V3/V4。

## 1. 安装（Windows PowerShell）

下载 ZIP 并解压到任意目录。在已有仓库的根目录打开 PowerShell。没有本地仓库时先运行 `git clone https://github.com/Xiangyue-8829/ai-research-atlas.git`，再 `cd ai-research-atlas`。将下面的路径换成实际解压位置：

```powershell
python "C:\path\atlas-data-pipeline\install_pipeline.py" .
git status
git diff
python -m pip install -r pipeline/requirements.txt
python -m unittest discover -s tests -p 'test_atlas_pipeline.py'
```

安装器添加管线、测试、独立数据页与 GitHub Actions 工作流，并在首页添加 Research Data 链接。发现同名不同内容文件会停止。无需复制或重建原始研究分类。安装器本身不推送。

## 2. 第一次真实采集

在 https://openalex.org/ 注册并在 Settings → API key 获取密钥。不要将密钥写入任何代码或公开提交。

```powershell
$env:OPENALEX_API_KEY = "YOUR_KEY"
python pipeline/build.py --since 2026-10-01 --per-field 30 --arxiv-limit 100 --github
python -m http.server 8000
```

打开 http://localhost:8000/research-data.html 。默认使用 OpenAlex 和 arXiv；指定 `--sources openalex,arxiv,openreview` 可同时采集已配置的 ICLR 会议样本。OpenReview 按 venue 采样，不受滚动日期限制。GitHub API 只补充论文摘要或 arXiv 注释里明确出现的仓库 URL 的 stars/forks/license；没有明确链接的论文不会被自动匹配代码仓库。

真实语义表示可选：

```powershell
python -m pip install 'sentence-transformers>=3,<6'
python pipeline/build.py --classifier hybrid --since 2026-10-01 --per-field 30 --github
```

Hybrid = TF-IDF + all-MiniLM-L6-v2 句向量的启发式组合；第一次运行下载公开模型。默认 lexical 不下载模型，适合低成本启动。候选分类阈值尚未用人工标注集校准，分数不是概率。

## 3. 定时更新与发布

核查文件后 `git add pipeline tests .github/workflows/atlas-literature.yml research-data.html PIPELINE_README.md index.html sitemap.xml`，提交并推送（如果已经生成了数据，也可添加 `data/research/`）。工作流文件位于 `.github/workflows/atlas-literature.yml`。在 GitHub 仓库 Settings → Secrets and variables → Actions → New repository secret，添加 `OPENALEX_API_KEY`。Actions → Atlas literature pipeline → Run workflow。默认每天 UTC 04:17 尝试更新（GitHub 调度不保证准时）。

默认只上传 `atlas-research-data` artifact，不自动写仓库。下载 artifact，将其中三个 JSON 放入仓库 `data/research/`，提交推送后，下一次运行才会在旧索引上追加。若希望无人值守自动发布，创建**仅限这个仓库、Contents: Read and write** 的 fine-grained PAT，设为 `ATLAS_PUBLISH_TOKEN` repository secret。若仓库保护规则禁止直接推送，则采用手工审核或另建 PR 工作流。不要在聊天、日志、公开文件中粘贴 token。工作流使用 PAT 而非默认 `GITHUB_TOKEN` 发布，因为默认 token 的提交不会触发 GitHub Pages 分支部署。此设计假设当前 Pages 从默认分支根目录发布；若另有发布源，需要相应调整。不要在此步骤更改现有 Pages 配置。

可选 repository variables：`ATLAS_CLASSIFIER=hybrid`、`ATLAS_OPENREVIEW=true`，控制定时任务。首次手动运行可直接选择 classifier 和 openreview。没有 PAT 时每日 artifact 不会自动积累之前未提交的数据。

## 4. 数据文件与研究知识图谱

- `data/research/index.json`: 规范化唯一论文记录、候选标签、12 种贡献类型、交叉矩阵、年份计数、仓库信息及收集说明。
- `data/research/graph.json`: field、paper、contribution、institution、repository 节点和关系边（classified_as、contribution_candidate、contributes、author_affiliation、mentions_repository、cites）。每条边带来源；分类/贡献/仓库提及不会被表述为已核实因果或实际采用。引用边仅限已收录 OpenAlex ID。
- `data/research/manifest.json`: 来源、查询窗口、收集状态、覆盖限制、计数、时间与分类器。
- `pipeline/config.json`: 各研究领域查询、arXiv 类别、OpenReview venue、样本上限。
- `pipeline/reviews.json` (可选): 以公开索引的 paper ID 为键，人工覆写候选标签。例如：`{"p-实际ID":{"field_ids":["A5"],"contribution_ids":["algorithm"],"basis":"人工阅读原始论文后审核"}}`。空数组表示审核后无该标签。不要使用示例 ID。

来源字段保存 API 返回 ID、链接、检索时间与检索式。按照 DOI/arXiv/OpenAlex/OpenReview ID 优先去重，必要时尝试规范化标题+第一作者+相近年份；不是完美的版本消歧。引用、机构、来源链接等元数据从上游获得。摘要用于内存中分类，**不写入公开 JSON**。没有全文抽取或复制 PDF。

## 5. 学术与统计边界

- 目前按查询和上限抽取样本，默认每个领域最多 30 条 OpenAlex 结果 + arXiv 100 条 + 可选 OpenReview 样本。重叠会去重，实际数量不等于理论上限。
- OpenAlex 的免费密钥及额度受其当前政策限制；无密钥只尝试第一页。arXiv 单连接请求间隔至少 3.2 秒；重试后仍失败会记录来源错误。
- 这是样本内部描述统计，不是 AI 全领域无偏普查。年度样本数不表示真实学术增长率。多标签统计总和可大于独立论文数。贡献标签为摘要触发的保守候选；不命中不代表没有该贡献。开放问题目前只检测显式措辞，不产生新的研究缺口结论，也不进行全文问题识别。
- 来源全部失败/无可用新记录时不覆盖旧文件；部分查询失败时保留旧记录并生成标明错误的索引。每个 JSON 采用临时文件替换，不是跨文件数据库事务。默认最多 25,000 篇；达到上限会停止，须先改用分片或后端数据库，不应直接提高上限造成浏览器负载和 GitHub 文件限制。
- 当前不实现完整的 2016–2026 文献普查、自动 novelty check、全量引文关系、经核实的 Benchmark 结果抽取、机构排名或真实 Research Flow。后续应建设增量游标/分片、持久化原始元数据的非公开存储、人工标注校准集、检索向量索引及全文证据审核；若进行论文级存储与再发布，需检查来源版权和条款。

## 6. 验证与文档

离线测试覆盖来源解析、ID 规范化、跨来源去重、分类、显式仓库提及、开放问题候选、矩阵、引用边及不发布摘要。测试使用合成记录，仅用于验证代码，未将其作为真实论文输出。当前运行环境无法联网调用 API；安装后首次 Actions 运行才可验证真实接口与密钥。Hybrid 模型未在当前环境实测。页面使用同源 JSON，未连接外部浏览器跟踪服务。

- https://help.openalex.org/api/authentication/ — OpenAlex authentication
- https://help.openalex.org/api/paging/ — OpenAlex pagination
- https://info.arxiv.org/help/api/user-manual.html — arXiv API
- https://docs.openreview.net/how-to-guides/data-retrieval-and-modification/how-to-get-all-notes-for-submissions-reviews-rebuttals-etc — OpenReview
- https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site — Pages publishing
