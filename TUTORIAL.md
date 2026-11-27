# 从零开始：把这个项目一步步做完

> 写给"第一次做 LLM 项目"的人。每一步都有**命令**、**你应该看到什么**、**如果不对怎么办**。
> 不需要提前学任何东西，遇到不懂的词，第 9 节有解释。

---

## 开始之前：怎么打开那个"黑窗口"

后面所有命令，都要在一个叫 **PowerShell** 的窗口里敲。它就是一个能打字的黑窗口，不用怕。

**方法 A（最简单，推荐）**

1. 按 `Win + E` 打开文件资源管理器
2. 在最上面的地址栏里，把路径整个删掉，输入 `F:\project_big`，回车
3. 进到文件夹后，**再点一次地址栏**，输入 `powershell`，回车

窗口弹出来，路径已经在这个文件夹里了。下面就能直接粘贴命令。

**方法 B（备用）**

1. 按 `Win + R`，输入 `powershell`，回车
2. 在黑窗口里输入 `cd F:\project_big`，回车

**怎么把命令放进去**

复制我给的命令 → 在黑窗口里**点鼠标右键**（或按 `Ctrl + V`）→ 按回车。

**先试一条，确认窗口是对的：**

```powershell
python --version
```

看到 `Python 3.15.x` 就说明窗口对了。如果看到"python 不是内部或外部命令"，说明 Python 没装好，先停下告诉我。

---

## 0. 先看地图

整个项目只有 6 步。每步都有明确的"做完标志"，不要跳步。

| 步骤 | 你做什么 | 做完的标志 | 时间 |
|---|---|---|---|
| 1. 拿数据 | 下载真实评论样本 | `data/raw/electronics_sample.jsonl` 有 1200 行 | 10 分钟 |
| 2. 跑基线 | 用关键词规则跑一遍 | 看到 658 个信号、`errors=0` | 10 分钟 |
| 3. 接模型 | 申请 API key，换成 DeepSeek | 信号变少但更准，`other` 大幅下降 | 30 分钟 |
| 4. 标注 | 人工标 60 条，再扩到 400 条 | `data/gold/gold_v1.jsonl` 有 400 条 | 2–3 小时 |
| 5. 评测 | 跑分、读报告 | `reports/eval_report.md` 有完整指标表 | 20 分钟 |
| 6. 对比 | 把几组实验放一张表 | `reports/comparison.md` 能直接抄进简历 | 半天 |

**顺序不能换。** 先说一句为什么：很多人上来就接最强的模型、跑一万条，然后发现"效果看起来还行"——但没有基线、没有黄金集，"还行"是没法证明的，也没法改进。这套流程是先立标尺，再量东西。

---

## 1. 环境（已经配好了）

在这个目录下，打开 PowerShell，所有命令都在这里执行：

```powershell
cd F:\project_big
python --version     # 应该显示 Python 3.15.x
```

不需要 `pip install`，这个项目是纯标准库的。

**目录里有什么：**

```
oppintel/        程序本体，你暂时不用改
prompts/         给模型的提示词，后面你会改这里
data/raw/        原始评论
data/gold/       人工标注（黄金集）+ 标注指南
data/out/        每次运行的产物
reports/         报告
scripts/         小工具：下载 / 导出标注表 / 导入标注 / 对比实验
```

---

## 2. 第一步：拿真实数据（10 分钟）

```powershell
python scripts/fetch_sample.py --category Electronics --limit 1200
```

**它干了什么：** 官方数据集的 Electronics 文件有 **6.5 GB**（解压后二十多个 G）。这个脚本只读取开头的一小段，边下边解压，拿够 1200 条就断开——实际只下了 0.3 MB。**不要自己去下那个完整文件。**

**你应该看到：**

```
[fetch] wrote 1200 reviews to data\raw\electronics_sample.jsonl (0.3 MB downloaded)
```

**为什么不自己爬：** 公开数据集有授权、可复现、量更大。爬虫在你这个阶段只会带来两个问题——法律风险和"跑一次就被封"的不稳定。面试官问"数据哪来的"，答"McAuley Lab 的公开数据集"比答"我爬的"安全得多。

**看看你拿到了什么：** 用记事本打开 `data/raw/electronics_sample.jsonl`，随便看两行。你会看到这种：

```json
{"rating": 3.0, "title": "Corners are too shallow", "text": "Generally speaking, I like the cover. I wish, though, that the corners were a bit deeper...", "asin": "B08XLXS9P4", ...}
```

真实评论就是这样的：有错别字、有反讽、有"总体不错但是…"。**先读 20 条**，比读任何教程都有用。

---

## 3. 第二步：先跑一遍规则基线（10 分钟）

```powershell
python -m oppintel.cli run --input data/raw/electronics_sample.jsonl --limit 400 --client heuristic --out-dir data/out/real
```

`--client heuristic` 表示用"关键词规则"而不是大模型。跑 400 条大约 1 秒。

**你应该看到：**

```
[normalize] kept=400 dropped_empty=0 dropped_duplicate=0
[run] done reviews=400 signals=658 errors=0 cost=$0.00000
```

**这一步的意义：给你一个"下限"。** 后面模型再差，也应该比这个好；如果没比它好，说明哪里出错了。

**打开看看它的毛病**（这一步很重要，是后面所有工作的动机）：

```powershell
python -c "import json,collections; p=[json.loads(l) for l in open('data/out/real/predictions.jsonl',encoding='utf-8')]; print(collections.Counter(s['category'] for x in p for s in x['signals']).most_common())"
```

你会看到类似：

```
[('other', 491), ('quality', 42), ('app_ux', 32), ...]
```

**658 个信号里有 491 个是 `other`**——也就是说规则知道你"有意见"，但完全不知道是什么意见。还有一条 `but the smallest buds fit great` 被标成了"尺码问题"，其实是夸。

这就是关键词方法的天花板，也是你要用大模型的理由。**记住这个数字，第 6 步要拿它对比。**

---

## 4. 第三步：接上真模型（30 分钟）

### 4.1 申请 key

1. 打开 <https://platform.deepseek.com/>，注册并登录
2. 左侧菜单找 **API keys** → **创建 API key** → 复制（只显示一次）
3. 充值少量金额（几元钱够跑几千条评论）

> 为什么选 DeepSeek：便宜、中文强、OpenAI 兼容。换成别家只要改 `.env` 里的 `DEEPSEEK_BASE_URL` 和 `OPPINTEL_MODEL`。

### 4.2 一步写进去（不用记事本）

```powershell
python scripts/set_key.py
```

它会提示你"把 key 粘贴到这里"，你**右键粘贴 + 回车**就行。然后它会：

1. 自动生成 `.env` 文件（不用你手动建，也就不会变成 `.env.txt`）
2. 用这个 key 真的发一个最小请求，当场告诉你能不能用

**成功的样子：**

```
[ok] 已写入 F:\project_big\.env
[..] 正在用这个 key 发一个最小请求测试……
[ok] 服务器已回复（820 ms，消耗约 40 tokens）
```

**失败的样子和原因：**

| 提示 | 意思 | 怎么办 |
|---|---|---|
| `key 不对（服务器返回 401）` | 复制错了 / 少了几位 | 回去重新复制，别带空格 |
| `账户余额不足（服务器返回 402）` | 没充钱 | 去平台充值几元钱 |
| `调用失败：network error` | 网络 | 检查能不能打开 platform.deepseek.com |

### 4.3 先自检一遍

```powershell
python -m oppintel.cli doctor
```

**全部通过的样子：**

```
环境检查

  [ok] Python 3.15.2
  [ok] 当前目录：F:\project_big
  [ok] 数据文件 electronics_sample.jsonl：1200 条
  [ok] .env 文件：有
  [ok] API key：sk-abc1...wxyz
  [ok] 提示词可加载（prompts/）

全部通过。下一步跑 200 条试试：
```

哪一项是 `[!!]`，它下面就有 `->` 告诉你去跑哪条命令。**不用猜。**

### 4.4 先跑 200 条

```powershell
python -m oppintel.cli run --input data/raw/electronics_sample.jsonl --limit 200 --client deepseek --out-dir data/out/deepseek
```

**你应该看到：**

```
[run] done reviews=200 signals=... errors=0 cost=$0.0xxx
```

- `errors=0` —— 没报错
- `cost` 通常是几分钱甚至更少
- 第一次跑会慢（每条 1–2 秒），第二次起因为**缓存**会瞬间完成（同样的输入不会再花钱）

**如果看到 `DEEPSEEK_API_KEY is empty`**：`.env` 没写进去，重新跑一次 `python scripts/set_key.py`。
**如果看到 `HTTP 401`**：key 错了或多了空格。
**如果看到 `HTTP 402`**：余额不足。

### 4.5 看看模型比基线好在哪

```powershell
python -c "import json,collections; p=[json.loads(l) for l in open('data/out/deepseek/predictions.jsonl',encoding='utf-8')]; print(collections.Counter(s['category'] for x in p for s in x['signals']).most_common(8))"
```

预期：`other` 明显下降，`quality` / `battery` / `shipping` 这些具体类别上来。如果 `other` 还是占一半，说明 prompt 需要调（见第 8 节）。

再随便挑 3 条，对比 `data/out/real/predictions.jsonl`（基线）和 `data/out/deepseek/predictions.jsonl`（模型）对同一条评论的判断。**这个对比要亲手做，比看指标有感觉。**

---

## 5. 第四步：标注（最重要，别跳过）

### 5.1 为什么要自己标

因为**没有标准答案，就没有"效果好不好"这回事**。你可以说"我觉得还行"，但面试官会问："好在哪？比谁好？"

黄金集就是标准答案。400 条里你自己定的对错，是你后面所有数字的地基。

### 5.2 生成标注表

```powershell
python scripts/make_label_sheet.py --limit 60 --out data/gold/label_sheet.csv
```

双击 `data/gold/label_sheet.csv` 用 Excel 打开。你会看到 16 列，其中 `s1_*` / `s2_*` / `s3_*` 已经被模型填好了猜测。

> 一个模型信号都没有的行（大约六成），三组格子全是空的——这些行要你判断"是真没问题，还是模型漏了"。

### 5.3 怎么填（三句话）

> **猜对了 → 什么都不用改。**
> **猜错了 → 改 type / category / severity / evidence。**
> **完全胡说 → 把那一行的 4 个格子清空。**

每行最多三个信号（`s1`、`s2`、`s3`）。没有信号的行，全部留空。

**唯一必须守住的纪律：`evidence` 必须从 `text` 列里面复制粘贴，一个字都不能改。** 标错了系统会报"quote not found"，不会悄悄放过。

字段怎么取，看 [标注指南](data/gold/label_guide.md)——尤其是 3.2 节的"易混三组"（shipping vs packaging、quality vs durability、setup vs compatibility）和第 4 节的边界案例。

### 5.4 先标 30 条，然后停下来

标到 30 条左右，你大概率会想改 schema（比如发现"味道/气味"没有对应类别）。**这是正常流程，不是返工。** 改 `oppintel/schema.py` 的 `Category` 枚举 → 重新生成表 → 重标这 30 条。

定下来之后，再扩到 400 条。改一次定义，之前标的全废，所以**宁可前 30 条慢**。

### 5.5 导回系统

```powershell
python scripts/import_labels.py --sheet data/gold/label_sheet.csv --reviews data/out/deepseek/reviews.jsonl --out data/gold/gold_v1.jsonl
```

**你应该看到：**

```
[import] 60 reviews, 32 with signals, 71 signals -> data\gold\gold_v1.jsonl
```

如果出现 `quote not found in source`，说明 `evidence` 被你改过或复制错了，按提示的行号回去改。

> ⚠️ 一定要用**同一次运行**的 `reviews.jsonl`。文本换了，字符位置就对不上，之前的标注全作废。

---

## 6. 第五步：评测（20 分钟）

```powershell
python -m oppintel.cli eval --gold data/gold/gold_v1.jsonl --pred data/out/deepseek/predictions.jsonl --reviews data/out/deepseek/reviews.jsonl --client deepseek
```

**你应该看到**一张表，然后打开 `reports/eval_report.md` 看完整版。

### 怎么读

按这个顺序看，别一上来盯着 F1：

1. **coverage 是不是 100%？** 不是的话，说明预测文件和黄金集对不上（通常是用错了 `reviews.jsonl`）。
2. **gate 的 P / R** —— 有没有该抓的没抓到（R 低），有没有不该抓的抓了（P 低）。
3. **detection 的 F1** —— 这是主指标。
4. **span 的 exact match / token F1** —— 引文抄得准不准。
5. **unsupported** —— 引文在原文里找不到的比例。这个应该接近 0，不是 0 就是有 bug。

### 三个数字的大白话

| 指标 | 白话 | 什么时候重要 |
|---|---|---|
| Precision | 你说的 10 条里，几条是对的 | 想省人工复核时重要 |
| Recall | 该抓的 10 条里，你抓到了几条 | 不想漏商机时重要 |
| F1 | 上面两个的调和平均 | 只看一个数时看它 |

**F1 0.6 不代表项目失败。** 信息抽取这个任务，字段级 F1 到 0.7–0.8 已经能用了。真正丢人的不是分数低，是**没有基线、没有黄金集、没有错误分析**。

---

## 7. 第六步：对比实验（半天，简历数字从这里来）

同样的黄金集，跑几组不同的配置，放一张表：

```powershell
# 组 1：关键词基线（你第 2 步跑过 400 条，这里用同样的 200 条重跑一份，保证可比）
python -m oppintel.cli run --input data/raw/electronics_sample.jsonl --limit 200 --client heuristic --out-dir data/out/base

# 组 2：两阶段 + 模型（你第 4 步已经跑过，就是 data/out/deepseek）

# 组 3：单阶段（去掉 gate，一次调用直接抽）
python -m oppintel.cli run --input data/raw/electronics_sample.jsonl --limit 200 --client deepseek --no-gate --out-dir data/out/nogate
```

> 每次 `run` 都用独立的 `--out-dir`，否则会混在一起。
> `--limit 200` 三次都要一致，否则比的是不同的评论集。

然后一张表出来：

```powershell
python scripts/compare_runs.py --gold data/gold/gold_v1.jsonl --reviews data/out/base/reviews.jsonl `
  --run baseline=data/out/base/predictions.jsonl `
  --run two-stage=data/out/deepseek/predictions.jsonl `
  --run no-gate=data/out/nogate/predictions.jsonl
```

结果写进 `reports/comparison.md`，**这张表就是简历上那句"F1 从 0.xx 提升到 0.yy"的来源**。

---

## 8. 卡住了怎么办

| 现象 | 原因 | 解决 |
|---|---|---|
| `ModuleNotFoundError: No module named 'oppintel'` | 不在项目根目录 | `cd F:\project_big` 再跑 |
| `DEEPSEEK_API_KEY is empty` | `.env` 没写进去 | 重跑 `python scripts/set_key.py`；或先跑 `doctor` 看哪一项红了 |
| `HTTP 401` | key 错、多了空格 | 重新复制，去掉引号 |
| `HTTP 402` | 没钱了 | 充值 |
| Excel 打开乱码 | 编码问题 | 表格是 UTF-8 BOM，用 Excel 直接打开应该正常；WPS 选 UTF-8 |
| `quote not found in source` | evidence 被改过 | 从 `text` 列复制，别手打 |
| `other` 占一半以上 | prompt 的类别说明不够具体 | 改 `prompts/stage2.md`，每个类别加一个反例 |
| 数字比基线还低 | 正常，模型不一定全面赢 | 看错误分析：是漏抽（补 few-shot）还是分类错（补类别定义） |
| 跑得慢 | 每条两个请求 | 正常；第二次起有缓存，基本秒回 |

---

## 9. 名词表（看不懂就回来查）

| 词 | 白话 |
|---|---|
| **schema** | 数据长什么样的约定：有哪些字段、每个字段能填什么 |
| **signal** | 一条"商机信号"：一处痛点 / 一个功能请求 / 一次竞品对标 / 一个流失意向 |
| **gate（门控）** | 先花最少的钱判断"这条评论值不值得细看" |
| **黄金集（gold set）** | 人工标好的标准答案，用来给模型打分 |
| **baseline（基线）** | 一个简单方法的成绩，用来证明复杂方法确实更好 |
| **F1** | 精确率和召回率的调和平均，越高越好 |
| **span / 证据** | 支撑结论的那句原文，必须能一字不差地在原文里找到 |
| **幻觉** | 模型说了原文没有的东西；这里用"引文能不能在原文里找到"来检测 |
| **few-shot** | 在提示词里放几个示例，让模型照着学 |
| **kappa（κ）** | 两个人独立标注的一致程度；低于 0.6 说明定义不清楚，不是模型的问题 |

---

## 10. 两周时间表（每天 2 小时）

| 天 | 做什么 | 产出 |
|---|---|---|
| D1 | 第 1–3 步：数据 + 基线 + 跑通模型 | 三份 predictions |
| D2 | 读 50 条真实评论，改 schema，写标注指南 | `label_guide.md` v1 |
| D3–4 | 标 60 条 → 扩到 200 条 | `gold_v1.jsonl` |
| D5 | 第 5 步，第一份评测报告 | `eval_report.md` |
| D6 | 看错误，改 prompt，重跑 | prompt v2 |
| D7 | 扩标到 400 条 | `gold_v1.jsonl` 完整版 |
| D8 | 第 7 步，三组对比实验 | `comparison.md` |
| D9 | 错误分析：哪类最容易错、为什么 | README 的"错误分析"一节 |
| D10 | 写 README、截图看板 | 可投递的仓库 |
| D11–12 | 简历 bullet + 面试自问自答 | — |

**如果只有一周**：砍掉 D9–D10 的打磨，只留"数据 → 模型 → 200 条黄金集 → 三组对比"。

---

## 11. 做完的验收清单

- [ ] `data/raw/` 里是真实数据，不是 demo 样本
- [ ] `data/gold/gold_v1.jsonl` ≥ 200 条，`import_labels` 没报错
- [ ] `reports/eval_report.md` 里有完整的六层指标
- [ ] `reports/comparison.md` 里至少三组，其中一组是基线
- [ ] `unsupported` 接近 0
- [ ] README 里有一节"错误分析"，写了 Top 3 失败模式
- [ ] 每个数字都能在报告里找到出处
