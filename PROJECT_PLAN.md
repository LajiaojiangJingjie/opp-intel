# 电商评论「商机情报」抽取 Demo — 项目方案

> 目标：一个能在简历上写 3 行、面试能聊 20 分钟、2 周内做得完的 LLM 项目。

---

## 0. 先想清楚：这个项目到底卖什么

面试官不缺"调 API 给评论打标签"的 demo。他们想看的是这三件事：

1. **定义能力**：你能否把"商机"这种模糊业务词，拆成可标注、可争议、可评测的字段
2. **可信度**：抽取结果能否被机械验证（证据必须来自原文，而不是模型编的）
3. **量化能力**：有没有 baseline、指标、成本、错误分析

所以项目主线是 **schema → 抽取 → 评测**。爬虫只是 data loader，越小越好，别把时间花在反爬上。

一句话定位：**"一个带证据溯源和完整评测的评论情报抽取系统"**，而不是"一个爬虫 + GPT"。

---

## 1. 数据从哪来（合规优先，三条路）

### 路线 A：公开数据集（推荐，0 风险，当天就能开工）

| 数据源 | 内容 | 备注 |
|---|---|---|
| Amazon Reviews 2018 / 2023 (McAuley Lab, UCSD) | 评论 + 评分 + 品类 + 商品 ID | 英文，几十 G，可按品类切片 |
| Yelp Open Dataset | review + business + 星级 | 适合"餐厅/服务"痛点 |
| ModelScope / HuggingFace 中文电商评论集 | 淘宝、京东、美团评论 | license 各异，先看说明 |
| 天池「电商评论」类赛题数据 | 中文，带标签 | 需注册，量适中 |

建议：**只切 1 个品类**（耳机 / 充电宝 / 咖啡机 / 扫地机器人），拿到 2000–5000 条做实验集，再挑 400 条做黄金集。品类窄，schema 才好收敛，"商机"才说得具体。

### 路线 B：公开 API / 官方平台

京东、淘宝开放平台需要商家资质，个人 demo 不现实。可作为"如果上线，接这里"的架构说明写在 README 里，反而显专业。

### 路线 C：自己写爬虫（最后考虑）

如果一定要爬，红线画清楚：

- 只抓**无需登录、公开可见**的评论页；遵守 `robots.txt`
- QPS ≤ 1，加 sleep，不并发轰炸
- **不**绕验证码、**不**伪造 UA 池 / 代理池、**不**逆向加密参数
- 只保留抽取结果 + 少量用于展示的原文片段，不做原始数据集的二次分发

简历上写"合规采集 + 限流"是加分（说明你有工程边界感），写"突破反爬"在大厂是减分。

---

## 2. 把"商机"定义成 Schema（最难、也最值钱的一步）

不要一上来写代码。先人工标 30 条，确认字段**可标、边界清晰、两人能标一致**，再冻结 v1。

```jsonc
{
  "review_id": "B07XXX-1234",
  "has_opportunity": true,          // 阶段一：这条评论有没有商机信号
  "signals": [                       // 阶段二：结构化抽取
    {
      "type": "pain_point",          // pain_point | feature_request | competitor_praise | switching_intent
      "category": "battery",         // logistics | quality | sizing | battery | customer_service | price | packaging | app_ux | other
      "summary": "标称 20000mAh 但实际只能给手机充两次，容量虚标",
      "evidence_span": "充满电给手机充两次就没电了",
      "char_start": 41,
      "char_end": 56,
      "severity": 2,                 // 1=随口吐槽 2=明确不满 3=劝退/退货
      "sentiment": "negative",
      "product": "小米充电宝 20000mAh",
      "competitor": null,
      "confidence": 0.86
    }
  ]
}
```

设计要点（面试必问，提前想好答案）：

- **`evidence_span` + 字符偏移**：让幻觉可被机械检测——span 不在原文里，直接判错。这是整个项目的技术亮点。
- **`type` 与 `category` 正交**：一个说"信号种类"，一个说"问题域"，二维聚合才有情报价值。
- **`severity`**：区分"吐槽"和"劝退"，用来做商机优先级排序，也是聚合排序的权重。
- **`has_opportunity` 拆到顶层**：支持两阶段管线，能单独评、能省钱。
- **枚举闭合**：category 用固定枚举 + `other`，否则评测时标签爆炸。

---

## 3. Pipeline（五步，不要做成一个大 prompt）

```
collect → normalize/dedup → stage-1 判定 → stage-2 抽取 → validate → aggregate
```

| 步骤 | 做什么 | 为什么 |
|---|---|---|
| collect | 数据集加载器 / 合规爬虫，统一成 `{id, text, rating, product}` | 换数据源不动下游 |
| normalize | 去 emoji、去"此用户未填写评价"、去重、超长截断（>1500 字取前 800 + 含关键词段） | 脏数据是小项目最大的隐性成本 |
| stage-1 | 便宜模型二分类：有无商机信号 | 可过滤 60–70% 无效评论，省钱且可单独评测 |
| stage-2 | 只对命中的做结构化抽取，JSON schema 强校验 + 重试 2 次 | 字段互不干扰，可单测 |
| validate | span 回查原文、枚举校验、缺字段兜底 | 把"幻觉率"变成可报指标 |
| aggregate | review 级信号 → **商机卡片**（category × 产品线：频次、severity 加权、Top3 证据） | 这一步才叫"情报"，不是"打标签" |

加分项（做 1 个就够，别都做）：

- **检索式 few-shot**：用 embedding 从池子里找 3 条相似样例塞进 prompt，和 zero-shot 对比
- **自一致性**：同一条跑 3 次看方差，只在小样本上做分析（贵）

工程上留一个 `LLMClient` 抽象（provider / model / temperature 可配），方便做"换模型"对比实验，也方便面试时讲架构。

---

## 4. 评测（决定这个 demo 是 60 分还是 90 分）

**黄金集**：400 条左右，人工标注。其中 100 条**双人标**，算 Cohen's κ，分歧仲裁后定稿——有 κ 值这一句，可信度立刻不一样。

### 指标表（按字段分开报，绝不只报一个总分）

| 维度 | 指标 | 说明 |
|---|---|---|
| 信号判定 | P / R / F1 | 二分类，正负样本都要有 |
| category | micro-F1 + 混淆矩阵 | 看最常混的两类（如 quality vs battery） |
| summary | BERTScore 或 LLM-judge 1–5 分 | 和人工摘要比，注意先验证 judge 与人的一致性 |
| evidence_span | Exact Match / token-overlap F1 | 严格口径，最容易掉分 |
| 结构可靠性 | JSON 合法率、字段完整率 | 工程指标，面试官爱问 |
| 幻觉 | unsupported claim 率 | span 不在原文 / 摘要含原文没有的信息 |
| 成本 | token/条、$/千条、p50/p95 延迟 | 一定要有 |

### 对比实验矩阵（至少 3 组）

| 组 | 目的 |
|---|---|
| TF-IDF + LogisticRegression + 规则抽 span | baseline，证明 LLM 真的有用 |
| zero-shot LLM | 下限 |
| 检索式 few-shot | 主要提升点 |
| 两阶段 vs 单阶段大 prompt | 成本 / 效果 trade-off |
| 便宜模型 vs 强模型 | 性价比结论 |

### 错误分析

按 **category / 评论长度 / 反讽·方言·emoji** 分桶，列 Top 5 失败模式，每条写"为什么会错 + 怎么修（或为什么不修）"。这一节写进 README，是面试时最容易被追问、也最容易加分的地方。

---

## 5. 工程与展示（够用就行）

```
opp-intel/
  oppintel/
    schema.py              # 枚举 + Signal/Extraction（唯一的真相）
    normalize.py           # 清洗、去重、前缀截断
    llm.py                 # DeepSeek 客户端 + 缓存 + 规则基线
    extract.py             # 两阶段管道 + JSON 解析 + 重试
    validate.py            # span 反查（幻觉检测）
    aggregate.py           # 商机卡片 + 简报 + HTML 看板
    storage.py             # jsonl 读写 + gold 自检
    cli.py                 # demo / run / eval / brief
    collect/amazon.py      # 数据集 loader
    evaluation/            # 指标 + 报告渲染
  prompts/                 # stage1.md / stage2.md
  data/raw/                # 原始评论
  data/gold/               # 黄金集 + label_guide.md
  data/out/                # 每次运行的产物（gitignore）
  reports/                 # eval_report / brief / dashboard
  tests/                   # 零依赖单测（unittest）
  README.md  requirements.txt  .env.example
```

技术栈：**纯标准库**（`urllib` 直连 API、`unittest` 跑测试），clone 下来就能跑；要换官方 SDK 或 pydantic，只动 `llm.py` 和 `schema.py`。

**看板**：`reports/dashboard.html` 自包含，按 `severity × 频次` 排序展示商机卡片、证据高亮、span 是否验证。

---

## 6. 两周排期（每天 3–4h）

| 天 | 任务 | 产出 |
|---|---|---|
| D1 | 选品类、拉数据、人工预标 30 条、冻结 schema | `label_guide.md` |
| D2 | normalize + 切数据集 + 写 baseline | baseline 指标 |
| D3–4 | LLM 抽取 + 校验 + 缓存，跑通 2000 条 | 可重跑的 pipeline |
| D5–6 | 标 400 条黄金集，双人一致性 | κ 值 |
| D7 | eval 脚本 + 第一版报告 | `eval_report.md` |
| D8–9 | 对比实验 + 错误分析 | 实验表 |
| D10 | 聚合 + Streamlit 看板 | 可演示 |
| D11 | README + 架构图 + 报告定稿 | GitHub 仓库 |
| D12 | 简历 bullet + 面试问答 self-check | — |

如果只有 1 周：砍掉 few-shot、自一致性、看板，只留 **schema + 两阶段 + 400 条黄金集 + baseline 对比 + 错误分析**。这五样是骨架，其余是装饰。

---

## 7. 简历怎么写

> 独立设计并实现电商评论商机情报抽取系统：定义 9 类需求/痛点信号 schema 与字符级证据溯源机制；采用「二分类过滤 + 结构化抽取」两阶段管线，在 400 条人工标注集（双人 κ=0.8x）上，category micro-F1 由 baseline 0.62 提升至 0.81，evidence span F1 0.74，幻觉率 18% → 4%，单条成本 $0.0012；产出按品类聚合的商机看板，支持证据回溯。

数字要真跑出来再填。没有数字的 bullet 在简历里等于没写。

---

## 8. 五个坑（踩一个就废一半）

1. **只做 demo 不做 eval** —— 直接掉到"会调 API"档
2. **没有 baseline** —— 无法证明 LLM 的价值，对比实验做不出来
3. **一个大 prompt 吐全部字段** —— 成本高、字段互相干扰、没法单测
4. **不校验 evidence span** —— 幻觉看不出来，面试一追问就露
5. **数据来路不干净** —— 聊到合规就尴尬，反爬经历在大厂是负资产

---

## 9. 立刻能动的四个动作

1. 选定 **1 个品类 + 1 个数据源**，下载 2000 条，看 50 条真实评论长什么样
2. 手工标 30 条，写出 `label_guide.md`（每个 category 给 2 个正例 + 1 个边界例）
3. 用 30 条跑一版 zero-shot prompt，肉眼看错在哪 —— 这一步决定 schema 要不要改
4. 冻结 schema，再开始写代码
