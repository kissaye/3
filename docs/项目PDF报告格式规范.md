# 项目 PDF 报告格式规范

接口：`GET /api/projects/{pid}/report/pdf`

## 页面编排（固定 5 段）
1. Project Summary
- 项目基础信息（名称、负责人、院系、状态、风险分、周期）
- 预算总额、累计支出、整体执行率
- 风险原因与 AI 总结（截断展示）

2. Rule Compliance
- 合规检查汇总（红/黄/通过）
- 支出级检查表（Expense、Category、Amount、Level、Issues）

3. AI KPI & Anomaly
- KPI 与异常字段并列展示
- 无数据时输出占位行

4. Evidence & Chain
- 证据核验汇总（总数、通过、失败、覆盖分）
- 区块链核验汇总（有链条、完整、失败）
- 支出级核验表（Chain、Integrity、Issues）

5. Structured Multimodal Evidence
- 结构化多模态条目（evidence_id、type、scene、confidence、keywords）

## 字体与样式
- A4 页面，固定边距
- 表头浅蓝底，正文细网格
- 支持中文字体自动探测（`msyh.ttf`/`simhei.ttf`/`simsun.ttc`）

## 多模态证据要求
当项目存在 `evidence_structured` 数据时，报告第 5 段必须展示该数据。

## 区块链证据要求
报告第 4 段必须展示：
- `has_chain_events`
- `chain_integrity_ok`
- `latest_chain_tx_id`
- `latest_block_hash`（摘要）
