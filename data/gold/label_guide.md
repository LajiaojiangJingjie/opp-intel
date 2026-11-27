# 标注指南 v1

> 这份文档比代码重要。字段定义改一次，代码改十分钟；定义不清，400 条标注全部作废。

## 1. 标注单位

一条评论 → 0..n 个 signal。顶层还有一个二分类 `has_opportunity`。

- 一条评论讲了两件不同的事（快递晚 + 电池虚标）→ 两个 signal。
- 一件事被说了三遍（"很烂，真烂，特别烂"）→ 一个 signal。
- 只夸不贬（"客服很快，产品很好"）→ 0 个 signal，`has_opportunity=false`。

## 2. 什么算 signal

**算**：评论给出了具体、可定位的落差信息，产品/运营可以据此做点什么。

- 具体缺陷（"盖子漏水""三周就起球"）
- 明确的功能缺失请求（"希望盖子能锁紧""希望支持 USB-C"）
- 在某个维度上夸竞品（"比我之前的 Osprey 差远了"）
- 明确的换购/退货/流失意向（"退了""换回原来的"）

**不算**：

- 纯好评（"很好用"）
- 只有情绪没有信息（"垃圾"）
- 只有星级没有文字
- 与产品无关的闲聊、卖家回复、广告

## 3. 字段规则

### 3.1 type（信号种类）

| 值 | 定义 | 典型句式 |
|---|---|---|
| `pain_point` | 产品没满足某个需求 | "用了两周就坏" |
| `feature_request` | 明确要求增加/改进 | "希望能…""应该配…" |
| `competitor_praise` | 在具体维度上夸竞品 | "比我之前的 X 好/差" |
| `switching_intent` | 明确的流失/退货/换购 | "退了""换回 X" |

判定顺序：先看有没有流失意向（`switching_intent` 优先级最高），再看是不是请求（`feature_request`），再看有没有点名竞品（`competitor_praise`），其余是 `pain_point`。

**注意**：同一句话可以既描述痛点又表达流失，这时拆成两条（"盖子漏水"=pain_point，"换回 Yeti"=switching_intent）。但如果只是"我要退货"而没有描述痛点，只标 switching_intent。

### 3.2 category（问题域）

只能取枚举值。易混的三组：

| 容易混 | 判据 | 例 |
|---|---|---|
| `shipping` vs `packaging` | 没到/迟到 → shipping；到了但包装破损 → packaging | "晚到两天" / "箱子压坏了" |
| `quality` vs `durability` | 到手即坏 / 做工差 → quality；用了一段时间才坏 → durability | "开箱就裂" / "三周后开线" |
| `setup` vs `compatibility` | 装不上、配不上、看不懂说明书 → setup；和设备不兼容 → compatibility | "说明书没用，配对花了很久" / "插不上我的相机" |

`other` 只给真的归不进去的（比如"味道难闻"）。如果 `other` 占比超过 5%，说明枚举要扩，而不是继续用 other。

### 3.3 severity（1–3）

| 值 | 含义 | 判据 |
|---|---|---|
| 1 | 抱怨 | 提了一嘴，不影响使用 |
| 2 | 不满 | 影响体验，但还在用 |
| 3 | 劝退 | 退货/退款/不会再买/完全不能用 |

severity 是聚合排序的权重，标错会直接改变"先修哪个"的结论，所以要标。

### 3.4 sentiment

`negative` / `mixed` / `neutral` / `positive`。指**这句证据**的情感，不是整条评论的情感。一段"东西不错但是…"里，后半句标 negative 或 mixed。

### 3.5 competitor

只有**点名**了竞品品牌/型号才填，否则 `null`。不要从"比之前的旧款好"推断品牌。

### 3.6 evidence_span

- **必须从原文复制粘贴**，一个字都不能改，不改标点、不补主语、不翻译。
- 长度 5–120 字符。
- 不跨句。宁可短一点，也不要为了一句完整的话跨两个句子。
- 如果一句话里有多个问题，只截取对应那个问题的那一段。

这是全项目最硬的规则：span 不在原文里，这条标注就是废的（`storage.load_gold` 会报错）。

## 4. 边界案例

| 评论 | 标注 | 理由 |
|---|---|---|
| "Works as described. Battery lasts about as long as my old one, which is fine." | 无 | 提到电池和旧款，但满意度是正的。**这是最容易误标的硬负例。** |
| "Great value for the price, but the power button is mushy." | pain_point / quality / severity 1 | 有褒有贬，取贬的那半句 |
| "The sound is good, but the app disconnects." | pain_point / app_ux | 产品好不代表没问题 |
| "Fast shipping, product perfect, would buy again." | 无 | 物流快是好事，不是商机 |
| "Support was great and sent a replacement." | 无 | 客服好评不是商机；但"产品坏了"若被提到，要单独标 |
| "Cheap plastic feel." | pain_point / quality / severity 1 | 太笼统，但"塑料感"算具体质感描述 |

**原则**：拿不准的时候，问自己"产品经理看完这条，会不会去改东西？"会 → 标；不会 → 不标。

## 5. 流程与质检

1. 先标 30 条，回看定义是否够用，改 schema，**重新标这 30 条**。
2. 冻结 v1 后标 400 条，其中 100 条由第二个人独立标。
3. 计算 Cohen's κ（signal 集合层面，按 `(type, category)` 匹配）。
   - κ < 0.6：定义有问题，回到第 1 步，别急着调模型。
   - κ 0.6–0.8：可接受，把分歧案例补进本文档第 4 节。
   - κ > 0.8：可以开始改模型了。
4. 分歧逐条仲裁，仲裁结果写进边界案例表——这份表会越来越长，它就是你的标注规范。

## 6. 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1 | - | 初版，12 条 demo + 16 个信号 |
