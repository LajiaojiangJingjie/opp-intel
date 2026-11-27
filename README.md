# 商机情报抽取 · Opportunity Intelligence

从公开电商评论里抽取结构化的**痛点 / 功能请求 / 竞品对标 / 流失意向**，每条结论都能回溯到原文的字符位置，并且带一套可复现的评测。

不是"爬虫 + GPT 打标签"。这个仓库的重点是两件事：

1. **把"商机"定义成可标注、可争议、可评测的字段**（`oppintel/schema.py` + `data/gold/label_guide.md`）
2. **让每一条抽取结果都能被机械验证**（`oppintel/validate.py`：引文不在原文里，就是幻觉）

---

## 核心设计

| 决策 | 为什么 |
|---|---|
| **两阶段**：先二分类"有没有商机"，再结构化抽取 | 真实数据里 60–70% 评论是"跟描述一样"，先过滤能省一大半成本；而且 gate 可以单独评测，召回掉了能立刻看见 |
| **不信任模型给的字符偏移** | 模型数不准字符。改为让它抄一句原文，偏移由 `locate_span` 反查。查不到 = 幻觉，直接可统计 |
| **`type` 和 `category` 正交** | 一个是"信号种类"，一个是"问题域"。二维聚合才有"某品类续航问题 37 次、其中 12 次是劝退级"这种情报 |
| **集合级评测 + span 对齐** | 一个错分类 = 1 FP + 1 FN，比"整体准确率"诚实得多 |

> 第一次做这类项目？跟着 **[TUTORIAL.md](TUTORIAL.md)** 走，一步一步都有命令和"你应该看到什么"。

---

## 快速开始（不需要 API Key）

```powershell
python -m oppintel.cli demo
```

会跑完 12 条样本、打分、生成三个文件：

- `reports/eval_demo.md` — 评测报告
- `reports/brief_demo.md` — 商机简报
- `reports/dashboard.html` — 看板（浏览器直接打开，证据高亮）

> ⚠️ demo 数据是**合成**的，预测来自**规则基线**。这些数字只证明管道跑得通，不能写进简历。换成真数据 + 真模型之后再取数。

跑测试（零依赖，`unittest`）：

```powershell
python -m unittest discover -s tests -v
```

---

## 接真模型

```powershell
python scripts/set_key.py        # 粘贴 key，自动写 .env 并当场验证
python -m oppintel.cli doctor    # 逐项自检，哪项不过就告诉你跑哪条命令
```

```powershell
# 1) 抽取（先 --limit 200 试跑，成本几厘钱）
python -m oppintel.cli run --input data/raw/electronics_sample.jsonl --limit 200 --client deepseek --out-dir data/out/deepseek

# 2) 评测（--reviews 必须是抽取时实际用的文本，span 才索引得对）
python -m oppintel.cli eval `
  --gold data/gold/gold_v1.jsonl `
  --pred data/out/run/predictions.jsonl `
  --reviews data/out/run/reviews.jsonl `
  --client deepseek

# 3) 聚合
python -m oppintel.cli brief `
  --pred data/out/run/predictions.jsonl `
  --reviews data/out/run/reviews.jsonl `
  --out reports/brief.md `
  --html reports/dashboard.html
```

模型调用有**内容寻址缓存**（`.cache/llm/`），同样的 prompt 第二次跑不花钱，也不会因为重跑产生不一致的结果。缓存命中的调用不计费。

---

## 数据从哪来

用公开数据集，别自己爬：

| 数据集 | 说明 |
|---|---|
| [Amazon Reviews 2023](https://amazon-reviews-2023.github.io/)（McAuley Lab, UCSD） | 推荐。按品类分文件，如 [Electronics.jsonl.gz](https://mcauleylab.ucsd.edu/public_datasets/data/amazon_2023/raw/review_categories/Electronics.jsonl.gz)，字段 `rating / title / text / asin / parent_asin` |
| [Amazon Reviews 2018](https://cseweb.ucsd.edu/~jmcauley/datasets/amazon_v2/) | 老版，字段 `overall / reviewText / summary`，loader 也支持 |
| Yelp Open Dataset | 适合"服务类"痛点 |

loader 会自动识别两种 Amazon 格式，也可以直接喂 `{"review_id","product","text","rating"}` 的自定义 jsonl。

**只切一个品类。** 品类不窄，"商机"就说不具体，schema 永远定不下来。

如果确实要采集：只抓无需登录、公开可见的评论；遵守 robots.txt；QPS ≤ 1；不绕验证码、不伪造 UA 池。简历上"合规采集 + 限流"是工程边界感，"突破反爬"在大厂是减分项。

---

## 管道

```
collect → normalize → stage-1 gate → stage-2 extract → validate → aggregate
          (去重/截断)   (有无商机)      (结构化 JSON)    (span 回查)   (商机卡片)
```

- **normalize**：反转义 HTML、去零宽字符、去样板句（"The media could not be loaded."）、按文本哈希去重、超长截断。
  截断**只截前缀**——任何中间截断都会让字符偏移失效。
- **gate**：便宜模型回 `{"has_opportunity": bool, "reason": str}`。解析失败时**放行**到阶段二（宁可贵一点，不要漏）。
- **extract**：只对命中的评论抽取，返回 `signals[]`；强制 `response_format=json_object`，解析失败会带修复提示重试一次（重试必须改 prompt，否则会命中缓存拿到同样的坏结果）。
- **validate**：`exact` → `case_insensitive` → `whitespace_normalized` 三级查找，都失败就标记 `span_verified=False`。
- **aggregate**：按 `(product, category)` 聚成卡片，`priority = Σ severity`，附 Top3 证据。

---

## 评测口径

| 层 | 指标 | 说明 |
|---|---|---|
| Gate | P / R / F1、正例率 | 二分类，正负样本都要有 |
| 检测 | `(type, category)` 集合级 micro P/R/F1 | 一个错分类 = 1 FP + 1 FN |
| 分类 | 每类 P/R/F1 + macro-F1 + 混淆对 | 看最常混的两类 |
| 证据 | exact match、token F1、span 验证率 | EM 很严，主要看 token F1 和验证率 |
| 可靠性 | JSON 合法率、API 错误率、丢弃字段数、重试修复数 | 工程指标 |
| 成本 | tokens/条、$/千条、p50/p95 延迟 | 面试高频问题 |

**对齐规则**：同一条评论内，按 `type` 分组，再按字符位置排序，逐位配对。
故意不用 span 重叠对齐——span 坏了不该连带把分类的功劳也判死。代价是一条漏抽会让后面的配对整体错位，这个影响会体现在混淆矩阵里，报告里写明了。

**标注质量自检**：`storage.load_gold` 会把每条 gold 的 `evidence_span` 拿去原文里查，查不到就报警——那是标注 bug，不是模型错。这个检查必须一直是 0 条。

---

## 当前结果

数据：Amazon Reviews 2023（Electronics 前 200 条真实评论），人工复核评测集 **60 条**（23 条有信号，38 个信号）。
评测口径、报告与对比表见 [`reports/`](reports/)。

| run | gate F1 | 检测 F1 | 精确率 | 召回率 | 分类 macro-F1 | $/千条 |
|---|---|---|---|---|---|---|
| keyword（关键词规则） | 0.646 | 0.111 | 0.088 | 0.152 | 0.109 | $0 |
| **TF-IDF + 逻辑回归**（5 折 CV） | 0.683 | 0.196 | 0.278 | 0.152 | 0.066 | $0 |
| llm-v1（首版 prompt） | 0.979 | 0.675 | 0.591 | 0.788 | 0.649 | $0.28 |
| **llm-v3（两阶段）** | **1.000** | **0.806** | **0.794** | **0.818** | **0.854** | **$0.39** |
| llm-v3 单阶段（`--no-gate`） | 1.000 | 0.761 | 0.711 | 0.818 | 0.816 | $0.53 |

> **怎么读这些数字（重要）**
>
> - **精确率可信**：每条模型建议都经过人工判断——模型给出建议的 24 条里，有 15 条被改动（62%）。
> - **召回率偏乐观**：评测集是在模型预标注基础上复核的，模型没提出信号的地方，人未必会补。
>   要严格估计需要盲标子集 + Cohen's κ，尚未做。
> - **`span EM` 不用于结论**：黄金集引文有 68% 沿用 v1 的输出，v1 在“引文完全一致”上有主场优势。
>   引用质量请看 `unsupported`（幻觉率），它衡量的才是“引文能否在原文中找到”。

三点结论：

1. **相对最强传统方法 F1 +0.61**（TF-IDF 0.196 → 0.806）——这是引入 LLM 的理由。
2. **prompt 迭代又 +0.13**（0.675 → 0.806），代价是成本 $0.28 → $0.39（prompt 变长 38%）
   ——这是可迭代性的证据，也是明确 trade-off，详见[错误分析](#错误分析)。
3. **两阶段比单阶段 F1 +0.045、成本 −27%**——这是[门控设计](#消融两阶段-vs-单阶段)被数字验证。

### 传统 ML 基线：为什么不用它

`scripts/train_tfidf_baseline.py`，**手写实现、不依赖 scikit-learn**：TF-IDF（unigram + bigram，
300 维词表，sublinear tf）+ 12 个 one-vs-rest 逻辑回归（稀疏 SGD、类别加权、截距校准）。

**评测协议**：5 折交叉验证。60 条分成 5 份，每条的预测都来自一个没见过它的模型——这样才和
LLM 的零样本结果在同一批 60 条上可比。

结果：**门控 F1 0.683 尚可，但检测 F1 只有 0.196**。

原因很具体——48 条训练样本摊到 12 个类别，多数类别只有 1–5 个正例：

- one-vs-rest 的概率几乎全平，没有一类能超过 0.5，只能退化成 argmax **单选**；
- 而且它几乎总是猜 `quality`（最大的类），macro-F1 只有 0.066；
- 词表放大到 1500 维后直接退化为 0（完美记住训练集，测试集全部判负）——最后压到 300 维才勉强能学。

**这说明的是“标注预算约束”，不是“传统方法一无是处”**：
如果标注量从 60 涨到 2000，TF-IDF 会显著变强，这个对比就不成立。
选 prompt-based 方案的真正理由是：**在 60 条标注、还要覆盖 12 个类别的约束下，从零训练不可行。**

### 消融：两阶段 vs 单阶段

去掉门控（`--no-gate`，每条评论直接进抽取阶段）后：

| | 两阶段 | 单阶段 | 差异 |
|---|---|---|---|
| 检测 F1 | **0.806** | 0.761 | −0.045 |
| 精确率 | **0.794** | 0.711 | −0.083 |
| 召回率 | 0.818 | 0.818 | 不变 |
| 成本/千条 | **$0.39** | $0.53 | **+27%** |

三个结论：

- **召回完全不变**：门控没有漏掉任何该抽的评论（gate R = 1.000）。
- **精确率掉了 0.083**：不做门控时，纯好评也会被硬抽，132 条信号里有更多假阳性。
- **成本反而更高**：门控虽然多了一次调用，但它是一次极短的分类调用（~200 tokens），把 63% 的评论挡在昂贵的抽取之外。

也就是说，**“先判断有没有，再决定抽不抽”既更准又更便宜**——这是这套管线里唯一被消融实验验证过的设计决策。

---

## 错误分析

### 第一轮：一个系统性偏差

v1 的分类混淆矩阵里有一行特别显眼：

```
quality -> compatibility  ×4
```

`compatibility` 精确率只有 **45%**。逐条看原文，模型把所有“与适配沾边”的问题都归成一类：
缺 NFC、Xbox 高码率断流、音箱支架太大、Kindle 壳装不上。

但它们分别是：**功能缺失**（quality）、**性能不足**（quality）、**尺寸不符**（sizing）、**型号不适配**（compatibility）。
只有一个真的该归 compatibility。

**改法**：在 prompt 里补一条判定顺序——

```
1. 有尺寸词（too large / too small / too short）→ sizing
2. 是“连不上 / 认不出 / 接口不对”→ compatibility
3. 是“宣传的功能没有”或“性能不行”→ quality
```

改完（v2）后 `quality -> compatibility` 从 4 次降到 1 次，精确率 0.591 → 0.806。

### 第二轮：修好一个，弄坏一个

v2 同时加了几条“不要抽取”的规则（因果猜测、后果、给其他买家的建议、用户接受的取舍）。
结果 gate 召回从 0.788 掉到 0.758——**它把 TV 那条误杀了**：

> a little **frustrated** with some of the initial set up - but nothing too bad.
> the remote seems a bit on the **cheap** side - but it works well.

规则写的是“用户接受了取舍 → 无信号”，模型就把 `but nothing too bad` 当成了接受。

**改法**：把规则改精确——**只要出现不满词（frustrated / cheap / noisy / bright），即使后面加 `but it works`，仍然算信号，只是严重度降到 1**。

一句话的差别，gate 回到 1.000，召回回到 0.818。

### 现在还剩什么错

v3 在 60 条上还剩 7 条与标注不一致。错误已经从“系统性偏移”变成“分散的个例”（混淆矩阵最大值 ×1），分四类：

**① 类别边界本身就模糊（2 条）**

| 原文 | 标注 | 模型 | 说明 |
|---|---|---|---|
| `When they work it's a very slow charge` | battery | quality | “充电”和“做工”没有唯一答案 |
| `you can do better for your $80 cost in getting a better fitting, lighter pair` | price + sizing | 多出一条 feature_request | 同一句话是“抱怨”还是“请求”，取决于读法 |

这类没法靠改 prompt 消除，只能靠标注指南把边界写死，并接受 κ 不可能到 1。

**② 合并规则用力过猛（1 条）**

手机壳那条本该是两条：

```
setup         · The case is difficult to open
compatibility · partially obstructs the camera and corners of the screen
```

v3 合并成了一条 `quality`。这是 v2 加的「一件事只输出一条」矫枉过正——它把“同一句话里的两个独立缺陷”也并了。

改法：把规则改成「**同一个缺陷的现象/后果/请求合并；不同缺陷即使在同一句里也分开**」。

**③ 真的漏了（1 条）**

> I personally would just buy an **AirPort Extreme**. That solved range problems for me

模型抽出了“网络被拖垮”，但漏掉了这条**点名竞品的对标**。`competitor_praise` 在 60 条里只出现 1 次，
样本太少，prompt 里也没针对它做强化。

**④ 标注 / 评测机制造成的假差异（3 条）**

- **格位截断**：望远镜那条实际有 6 个问题，标注表只有 3 格，被砍掉的 `setup`（没说明书）在评测里变成了模型的“多抽”。
- **黄金集自身可能有错**：机箱那条标注写 `compatibility`，但 `not big enough` 是尺寸线索，按判定规则应是 `sizing`。
- **条件句**：`This would be ok if the price wasn't so high` 是“如果便宜点我就认了”，不是独立的价格投诉，模型却单独抽了出来。

> 这一类的存在说明：**评测不是“模型 vs 真理”，是“模型 vs 人的判断”，而人的判断也会错、也会被工具限制。**
> 所以报告里同时列「模型错」和「标注可能错」，而不是把差异一律算成模型的问题。

### 已知局限

| 局限 | 影响 | 怎么补 |
|---|---|---|
| 评测集由预标注复核而来 | 召回率偏乐观 | 盲标子集 + κ |
| 每条最多 3 个信号 | 复杂评论被截断，抬高“多抽” | 扩到 5 格或按严重度取 top-k |
| 规则基线较弱（关键词） | 提升幅度可能被高估 | 已有 TF-IDF+LR 作为强基线，但仍受标注量限制 |
| 只做了单品类（Electronics） | 泛化性未验证 | 换 Home_and_Kitchen 复跑 |
| 英文 only | 中文需重写 prompt | 换 prompt + 中文类别示例 |
| 严重度未纳入指标 | severity 错判不扣分 | 加 severity 准确率（配对信号上算） |

---

## 目录

```
oppintel/
  schema.py         # 唯一的真相：枚举、信号、抽取结果
  normalize.py      # 清洗、去重、前缀截断
  llm.py            # DeepSeek 客户端（urllib，零依赖）+ 缓存 + 规则基线
  extract.py        # 两阶段管道 + JSON 解析 + 重试
  validate.py       # span 反查（幻觉检测）
  aggregate.py      # 商机卡片 + 简报 + HTML 看板
  storage.py        # jsonl 读写、gold 加载与自检
  cli.py            # demo / run / eval / brief
  collect/amazon.py # 数据集 loader
  evaluation/       # 指标 + 报告渲染
prompts/
  stage1.md         # gate prompt
  stage2.md         # 抽取 prompt（含 3 个示例）
data/
  raw/demo_sample.jsonl
  gold/demo_gold.jsonl
  gold/label_guide.md   # 标注指南，比代码重要
tests/                  # 38 个单测，零依赖
reports/                # 生成物
```

---

## 设计 FAQ

**为什么不用官方 SDK / LangChain？**
管道只需要一个 `chat()`。用 `urllib` 换来"clone 下来就能跑"，对作品集比多一层抽象更值钱。要换 SDK 只改 `llm.py`。

**为什么不用 pydantic？**
同理，零依赖。`schema.py` 里的 `coerce_*` 做了模型漂移的兼容（`battery_life` → `battery`，未知值 → `other` 而不是丢弃）。丢弃未知值会隐藏漂移、虚高 precision，所以未知值保留并计入 `other`。

**两阶段真的比一个大 prompt 好吗？**
这是这个仓库最值得被追问的点。可复现的对比：`--no-gate` 参数跑一遍单阶段，比 F1 和 $/千条。结论要自己跑数据，不要抄。

**摘要质量怎么评？**
目前只有 token F1（在 span 上）。下一步接 LLM-as-judge，但**先要验证 judge 和人工的一致性**，否则只是换了个不准的尺子。

---

## 下一步

按性价比排序：

1. **扩到 200 条标注**：60 条里一条错就是 1.5 个百分点，样本再大一点数字才稳。
2. **修“合并过度”**：把「一件事只输出一条」改成「同一缺陷的现象/后果/请求合并，不同缺陷分开」，
   预期能补回手机壳那条的两个信号。
3. **检索式 few-shot**：用 embedding 从池子里取 3 条相似样例塞进 prompt，和 zero-shot 对比。
4. **中文版**：换 prompt + 补中文类别示例（数据可用 ModelScope / 天池的中文电商评论）。
5. **盲标 + κ**：只在需要对外主张“召回率”时才做，否则性价比不高。

已经明确**不做**的：自一致性投票（贵且收益不确定）、主动学习（数据量太小，用不上）。
