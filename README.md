# zh-coach · 中文口语教练

给在中国生活/工作的外国人的**带教 + 带练**中文 agent：先讲清一个真实场景怎么说，再陪你角色扮演，每句话当场纠错，课后复盘并把错误变成明天的复习卡。

不是词卡 App。词卡解决"认不认识"，这里解决"敢不敢开口、说得体不得体"。

| 生活场景（8） | 商务场景（6） |
|---|---|
| 菜市场砍价 · 餐厅点餐 · 打车 · 租房看房 · 看病买药 · 快递外卖客服 · 理发 · 找物业 | 会议开场 · 供应商谈价 · 微信跟进客户 · 商务饭局 · 客户电话 · 中文面试 |

## 三个模式（一次完整学习循环）

1. **带教 Teach** — 场景简报：情境、你的任务、角色、6 条高频句型（中文/拼音/英文/什么时候用）、词汇、文化提示（专挑老外容易误解的点）、示范对话、第一句该说什么。
2. **带练 Drill** — agent 扮演菜贩/客户/HR，用中文跟你对话；你说的每句当场给纠错卡（`你说了 X → 更自然 Y`，带拼音和一句原因），并推进任务目标。
3. **复盘 Debrief + 复习 Review** — 课后总结：做到了什么、错误类型分布、3 条必改句、5 条明天重练的句子；被纠错的句子自动进 SM-2 间隔复习队列。

## 快速开始

```bash
cd active/language/zh-coach
python3 -m venv .venv && .venv/bin/python -m pip install -e ".[dev]"

# 1) 体检：provider / key / 场景库 / 状态目录
.venv/bin/zh-coach doctor

# 2) 网页版（手机浏览器打开同一地址即可）
.venv/bin/zh-coach serve --port 8787
# → http://127.0.0.1:8787  手机：http://<你的局域网IP>:8787

# 3) 终端版（最快试一下）
.venv/bin/zh-coach lesson market-bargain --level hsk2
```

API key 解析顺序：`ZH_COACH_API_KEY` → `DEEPSEEK_API_KEY` → `~/.hermes/config.yaml` 里 `base_url` 匹配的 provider 块。换 OpenAI / 本地 vLLM：

```bash
ZH_COACH_PROVIDER=openai ZH_COACH_BASE_URL=http://localhost:8000/v1 ZH_COACH_MODEL=qwen2.5 \
  .venv/bin/zh-coach serve
```

## 架构

```
data/scenarios/*.json        14 个场景（数据驱动：加场景 = 加一个 json 文件）
data/eval/cases.json         离线对话评测集（纠错 / 语气 / 幻觉）
        │
   coach_engine/ ── 通用内核：briefing → role-play → 逐句纠错 → SRS
     ├─ engine.py    阶段机与编排（产品不得复制这份政策）
     ├─ schema.py    输出规范化；v1 字段 zh/pinyin/en，并带 target/reading/gloss
     ├─ srs.py       错句卡片的 SM-2 间隔复习
     ├─ eval.py      离线评测（不调 LLM）
     └─ speech.py    ASR/TTS 插件口；TTS 对齐 brynn-tts POST /synthesize
        │
   zh_coach/     ── 中文产品薄壳
     ├─ coach.py     把场景库、HSK 表、普通话 prompt 注入内核
     ├─ prompts.py   每个任务一个 prompt + 严格 JSON schema
     ├─ levels.py    HSK1-5 策略表
     ├─ scenario.py  启动时全量校验
     ├─ llm.py       LLM 网络边界
     └─ store.py     磁盘边界
        │
   server.py     stdlib HTTP：JSON API + 静态页面
   cli.py        终端适配器（同一套 Coach 方法，无重复策略）
web/            移动优先单页：浏览器语音朗读/识别、拼音开关、字卡复习
```

关键设计：

- **通用性**：UI 类型/难度/场景都不靠 if 堆叠。新增难度 = 加 `LEVELS` 一行；新增场景 = 加一个 JSON；新增语言目标 = 换 `data/` 与 prompt，管线不动。
- **失败可观测**：模型输出不合 schema 会带 excerpt 抛 `CoachError`；未知 action 记为 `ok: false` 而不是静默丢弃；模型自报的进度与服务器动作冲突时以服务器为准。
- **可恢复**：会话落盘（`~/.zh-coach/sessions/`），进程重启后仍可 `debrief`。
- **零运行时依赖**：只有 stdlib。`pypinyin` 是可选的离线兜底（当前未启用，拼音由模型产出）。

## 扩展

**加一个场景**：复制 `data/scenarios/haircut.json`，改 `id`（必须等于文件名）、`kind`、`phrases`（≥4）、`success_criteria`（≥3）、`vocab`（≥5）、`culture_notes`（≥1）、`twists`。重启即生效，校验器会报出所有问题。

**加一个难度**：在 `src/zh_coach/levels.py` 的 `LEVELS` 加一行（含 `grammar_rules`、`max_corrections`、`speech_rate`）。前端通过 `/api/levels` 自动拿到显示策略，不用改 JS。

**换成真正的工具调用**：`tools.REGISTRY` 是白名单；把 `actions` 数组换成 OpenAI `tools` 协议只需改 `coach._checked` 与 `prompts`，`tools.run_actions` 的执行与可观测性保持不变。

## 测试

```bash
.venv/bin/python -m pytest -q     # 逻辑 / 编排 / HTTP / 内核 / 评测 / 语音插件，无外网
.venv/bin/python -m coach_engine.eval   # 离线对话评测集
npm test                          # 9 个前端视图逻辑测试（node:test）
.venv/bin/python scripts/live_smoke.py market-bargain hsk2   # 真实 API 端到端（花钱）
```

语音插件默认不联网。要对齐后的 brynn-tts 服务时设置 `ZH_COACH_TTS_URL`（或 `BRYNN_TTS_URL`），内核会 `POST /synthesize`。不要把 womenSci、kepu-video、video-audiobook 当作 TTS 后端。

`test_coach.py` 用 FakeLLM 覆盖：teach 建立会话、turn 执行动作（建卡片/标目标）、英文输入提示、连续出错降级、连续正确升级、坏 JSON 修复、放弃时清晰报错、debrief 关闭会话、复习评分与调度。

## 已知限制

- 语音走浏览器 `SpeechRecognition`（Chrome/Edge/Safari 支持 `zh-CN`；Firefox 不支持，麦克风按钮会隐藏）。iOS 需要 HTTPS 或 localhost，局域网 HTTP 下录音不可用 —— 此时用手动输入。
- 拼音由模型生成，偶有儿化/多音字小偏差；对教学可接受，但不要当作发音权威。
- 纠错质量取决于模型；prompt 已限制每轮最多 1-3 条并禁止重复纠错同一处，但 debrief 的"错误类型"判断偶尔会把语序问题归成"缺量词"。
- 不做离线模式：每次教学/纠错都要调 LLM。

## 与 espa-coach 的区别

`espa-coach` 是离线西语闪卡 + 变位测验（纯静态，无后端）。`zh-coach` 是 LLM 驱动的口语角色扮演：核心价值在"根据你说的那句话给纠错 + 推进剧情"，需要后端和 API key，因此不做 APK 打包（见 `docs/ARCHITECTURE.md` 的 Target 判定与工程约束）。
