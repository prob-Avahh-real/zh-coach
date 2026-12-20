# zh-coach

给在中国生活的外国人的中文口语带教：场景讲解、角色扮演、当场纠错、课后复习卡。

## 用途与 Target 判定

| 平台 | 需要? | 方式 |
|------|-------|------|
| 移动端 | 可选 | 手机浏览器打开 `zh-coach serve`；本目录没有原生壳 |
| 智能硬件 | 不适用 | 无穿戴输入 |

## 命令

```bash
python -m pytest -q
python -m coach_engine.eval
npm test
```

## Harness / Loop（助手）

- 遵循根 `/Users/skat/AGENTS.md` Harness + Loop
- Guide = 本文件；Sensor = `python -m pytest -q` + `python -m coach_engine.eval` + `npm test`
- 同类失误第二次 → 规则或测试（棘轮）

## 验证环 / Done

```bash
python -m pytest -q
python -m coach_engine.eval
npm test
```

**Done 示例**：上面的验证命令通过。目标表里标成可选或未实现的壳可以搁置。
