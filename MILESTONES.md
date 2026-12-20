# Milestones

## M0 · 原型（已完成）
- [x] 场景 schema + 校验器 + 14 个场景（8 生活 / 6 商务）
- [x] DeepSeek 真实调用跑通 teach → turn → debrief
- [x] 结构化输出：解析 → 校验 → 一次修复 → 失败带 excerpt

## M1 · 单场景闭环（已完成）
- [x] 五档难度策略表（句长/拼音/翻译/纠错条数/语域）
- [x] 逐句纠错卡 + 目标进度（以服务器动作为准）
- [x] 错句进 SM-2 队列；`review_next` / `review_answer` 闭环
- [x] 会话落盘、可恢复、可 debrief
- [x] CLI：doctor / scenarios / teach / lesson / say / debrief / review / answer / serve
- [x] Web：移动优先、拼音/英文开关、语音朗读与跟读、复习队列

## M1.5 · CoachEngine 内核（Wave 1）
- [x] 抽离 briefing → role-play → 逐句纠错 → SRS 状态机（`coach_engine`）
- [x] zh-coach 退化为中文产品薄壳
- [x] 离线对话评测集：纠错准确率、语气得体度、幻觉率
- [x] 语音插件口对齐 brynn-tts `POST /synthesize`（默认不调用）

## M2 · Beta（进行中）
- [x] 自适应难度（连续出错降级 / 连续正确升级，≥2 轮才动）
- [x] 英文输入兜底：给中文模板而不是扣分
- [x] debrief 兜底推荐下一个场景（同 kind、最少练过、难度接近）
- [x] 错误类型聚合（同类型合并计数）
- [ ] 场景 20+（补：银行开户、手机营业厅、健身房、医院复诊、展会接待、工厂验货）
- [ ] 发音维度：接入真实 ASR 置信度/声调比对，而不只是文本纠错
- [ ] 多用户档案（当前是单机单档 `~/.zh-coach`）

## M3 · Release（未开始）
- [ ] 打包为可分发形态（Docker / 一键脚本），支持远程部署给多人用
- [ ] 教学效果度量：复习留存率、场景完成率、纠错复发率
- [ ] 内容审校流程（母语者过一遍 14 个场景的语域与真实性）
