# AI 使用说明（用于参赛报名表填写）

参赛作品中的任意内容，若有使用 AI 技术生成的，则需在参赛报名表中注明使用的工具及技术路径。现对本作品涉及的 AI 工具与技术路径说明如下（可直接复制到报名表）。

## 1. 使用的 AI 工具与模型

- 大语言模型（LLM）：默认使用智谱 AI（ZhipuAI）API。
  - 模型：`glm-4.7-flash`
  - 鉴权：通过环境变量 `ZHIPU_API_KEY`（不写入仓库、不出现在前端）
  - 说明：后端封装统一 LLM 客户端，支持与 OpenAI-compatible 供应商（如 NVIDIA NIM）按模块混合使用与切换
- 视觉多模态（图片识别/发票字段抽取）：可切换至 NVIDIA NIM（OpenAI-compatible）后启用
  - 接口：`https://integrate.api.nvidia.com/v1/chat/completions`
  - 模型：`meta/llama-4-maverick-17b-128e-instruct`
  - 鉴权：通过环境变量 `NVIDIA_API_KEY`
  - 用途：多模态证据图片场景/人数/关键物体抽取；发票图片字段抽取（items/total/reasonable）
- 多模态（图片/音频）：
  - Phase 5 以本地轻量处理与结构化抽取为主（文件上传、元数据解析、关键词/摘要等），并支持通过 OpenAI-compatible LLM 对已抽取的信息做文本归纳与结构化（可选开关见配置）。

- 开发辅助（非系统运行时）：团队在代码/文档/页面文案迭代阶段使用了生成式 AI（例如 Codex/ChatGPT 类工具）进行“代码建议、重构建议、文案草拟、格式整理”。所有提交内容均由团队人工复核与改写后定稿。

## 2. 技术路径（系统内的调用链）

- 知识库构建（RAG-lite）：
  - 原始制度/规则文件：`data/knowledge_raw/*`
  - 构建脚本：`python src/build_knowledge_base.py`
  - 产物：`configs/knowledge_base.yaml`
  - 检索接口：`POST /api/knowledge/retrieve`（由后端在规则引擎提示词中注入检索片段）
- 大模型动态规则引擎 / AI 决策：
  - 前端：`frontend/bigModel/AIpudding.html`
  - 后端入口：`POST /api/rule_engine`（`src/api_server.py`）
  - 规则引擎：`src/rule_engine.py`（组装上下文 + 规则库 + RAG 检索结果）
  - LLM 客户端：`src/llm_client.py`（智谱 SDK + OpenAI-compatible 兼容调用）
  - 输出：结构化审计步骤/证据清单/建议，并包含置信度与可解释性字段（用于展示与复核）
- 多模态与凭证证据链（用于审计可追溯）：
  - 上传接口：`POST /api/multimodal/upload`、`POST /api/voucher/upload`
  - 数据落库：SQLite（`data/app.db`）+ CSV 导出（`data/*.csv`）
  - 证据覆盖检查与自动任务：`/api/process/deadlines`、`/api/process/deadlines/scan`

## 3. AI 生成内容范围（作品中哪些内容由 AI 生成/辅助）

- 系统运行时生成：
  - 治理问答、动态规则/审计步骤建议、风险摘要、证据要点归纳等由大模型生成（以结构化 JSON 形式返回并在前端展示）。
- 开发/演示阶段生成：
  - 部分测试数据、说明文案、技术报告/答辩材料由生成式 AI 辅助起草；最终由团队人工校对与确认后用于演示与提交。

## 4. 人工复核与合规说明（简述即可）

- 人工可干预：系统提供人工复核接口，对大模型生成的规则建议支持“批准/驳回/覆盖”，避免纯 AI 自动决策。
- 数据与隐私：API Key 仅通过环境变量配置；演示与对外材料采用脱敏/匿名化；如涉及真实数据须获得校内授权并按《个人信息保护法》《数据安全法》等要求处理。

## 5. 模型切换说明（可写入备注）
系统支持“按模块切换模型供应商”：规则/风险可用智谱，视觉多模态可用 NVIDIA NIM；可通过后端接口 `POST /api/ai/providers/switch` 或 AI 决策页面的切换控件进行切换。API Key 始终仅以环境变量方式管理。

---

## 报名表简版（可直接粘贴）

本作品在“AI 决策/动态规则引擎/证据要点归纳/多模态证据抽取”模块使用生成式 AI。技术路径为：前端页面触发治理问题或上传凭证/证据 -> FastAPI 后端接口（`POST /api/rule_engine`、`POST /api/multimodal/upload`、`POST /api/voucher/upload`）-> 规则引擎组装结构化项目数据 + RAG 知识检索（`data/knowledge_raw/*` 构建 `configs/knowledge_base.yaml`）-> 按模块调用大模型：规则/风险默认使用智谱 `glm-4.7-flash`（环境变量 `ZHIPU_API_KEY`），视觉多模态默认使用 NVIDIA NIM `meta/llama-4-maverick-17b-128e-instruct`（环境变量 `NVIDIA_API_KEY`）-> 输出结构化审计步骤与证据要点，并支持人工复核/覆盖。API Key 仅以环境变量方式管理，不写入仓库；对外演示数据经脱敏/合成。
