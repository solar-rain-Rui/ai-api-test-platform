# AI API Test Platform — V1.0 开发路线图

> 本文件是《PROJECT_PLAN.md》的可执行拆分版本，用于指导逐任务开发。
> 目标：以最小必要功能，尽快完成一个「可运行、可演示、质量可靠」的 V1.0。
> 原则：每次只做一个边界清晰的任务，验收通过后再进入下一个；不擅自增加规划之外的技术栈或功能。

---

## 1. 项目当前状态

### 1.1 已经具备

| 项目 | 状态 |
|---|---|
| `PROJECT_PLAN.md` | ✅ 已存在且完整（V1.0 范围、技术选型、架构、数据模型、RAG/LLM/评估设计、测试策略、4 日计划均已明确） |
| `.idea/` | ✅ PyCharm 工程配置（与本项目业务无关，属 IDE 本地文件） |
| `main.py` | ⚠️ PyCharm 默认生成的样例脚本（`print_hi`），与项目无关，后续应移除或替换 |

### 1.2 还缺少

- 项目包结构 `src/ai_api_test_platform/`（全部模块）
- 依赖与工程配置：`pyproject.toml` / `requirements.txt`、`.env.example`、`.gitignore`
- 配置模块 `config.py`、数据模型 `schemas/`
- 输入解析 `ingestion/`、RAG `rag/`、生成 `generation/`、评估 `evaluation/`、编排 `services/`
- Streamlit 入口 `app.py`
- 示例数据 `data/examples/`、检索评测集 `data/evaluation/`
- 测试 `tests/`（unit / integration）
- 文档 `README.md`、`docs/`
- Git 仓库初始化与首次提交

### 1.3 任务拆分采用的前提假设

1. **Python 3.11** 可用（在 T01 中验证，不满足则先解决环境）。
2. 尚无虚拟环境与依赖，T01 统一创建 `.venv` 并做 editable install。
3. **无 GPU**，BGE Embedding 用 CPU 推理（第一版前提）。
4. 示例文档优先使用 **OpenAPI 3.0.x**（`openapi-spec-validator` 对 3.1 支持不完整，见第 5 节调整建议）。
5. Git 尚未初始化，T16 统一处理 `.gitignore`、密钥检查与首次提交。
6. 开发顺序严格遵循依赖关系：先工程与模型 → 解析 → RAG → 生成/评估 → 编排/界面 → 集成与交付。

---

## 2. 总体开发阶段

| 阶段 | 任务 | 目标 | 依赖关系 |
|---|---|---|---|
| 阶段一：基础工程与数据模型 | T01–T02 | 建立可运行、可测试、可导入的项目骨架，并定义全项目统一的数据模型 | 无前置，是后续一切的基础 |
| 阶段二：输入解析 | T03–T04 | 把 OpenAPI 与业务文档变成结构化、带来源的数据 | 依赖阶段一的数据模型 |
| 阶段三：RAG 索引与检索 | T05–T08 | 业务规则向量化、本地持久化、Top-K 检索，并用固定评测集验证检索效果 | 依赖阶段二产出的规则片段 |
| 阶段四：LLM 生成与质量评估 | T09–T12 | 调用 DeepSeek 生成结构化用例，并用确定性规则评估用例质量 | 依赖阶段二的接口模型、阶段三的检索规则 |
| 阶段五：流程编排与 Web 界面 | T13–T14 | 串联全流程，提供可演示的 Streamlit 界面 | 依赖前面所有核心模块 |
| 阶段六：集成测试与交付 | T15–T16 | 离线端到端验证、补齐文档、清理交付物 | 依赖阶段五完成 |

> 阶段一 → 二 → 三 → 四 → 五 → 六 基本为串行依赖。阶段四的「质量评估」(T12) 与阶段三在数据上是解耦的，但为了循序渐进，仍建议按顺序完成。

---

## 3. 完整任务清单

| 编号 | 任务名称 | 所属阶段 | 前置依赖 | 核心交付结果 |
|---|---|---|---|---|
| T01 | 项目骨架、依赖管理与配置加载 | 一 | 无 | 可导入、可跑 pytest 的工程骨架 + 配置读取 |
| T02 | Pydantic 数据模型定义 | 一 | T01 | ApiOperation/ApiParameter/BusinessRule/RetrievedRule/TestCase/EvaluationReport 模型 |
| T03 | OpenAPI 解析与接口标准化 | 二 | T02 | `openapi_parser.py` + 示例 `user_api.yaml` + 解析为 ApiOperation |
| T04 | 业务规则文档加载与规则切分 | 二 | T02 | `document_loader.py` + `rule_chunker.py` + 示例规则文档 + 稳定 rule_id |
| T05 | Embedding 服务（抽象 + Fake + BGE） | 三 | T01、T02 | `embedding_service.py`（可注入 Fake，BGE 走 CPU） |
| T06 | ChromaDB 向量存储 | 三 | T02、T05 | `vector_store.py`（PersistentClient、upsert、metadata、防重复） |
| T07 | 检索器（Query 构造 + Top-K） | 三 | T05、T06 | `retriever.py`（接口 Query 构造 + Top-K + RetrievedRule 组装） |
| T08 | RAG 检索评测（Hit@K / Recall@K） | 三 | T04、T07 | `retrieval_evaluator.py` + 评测集 + 指标计算 |
| T09 | DeepSeek LLM Client | 四 | T01 | `llm_client.py`（配置化、错误处理、可 Mock） |
| T10 | Prompt Builder | 四 | T02、T03、T07 | `prompt_builder.py`（组装接口 + 规则 + 约束 + JSON 结构） |
| T11 | 测试用例生成器 | 四 | T02、T09、T10 | `testcase_generator.py`（JSON 解析 + Pydantic 校验 + 有限重试） |
| T12 | 测试用例质量评估器 | 四 | T03、T07、T11 | `quality_evaluator.py`（接口/参数/场景/引用/未知行为检查） |
| T13 | Pipeline 流程编排 | 五 | T03、T04、T07、T08、T11、T12 | `services/pipeline.py`（索引/检索/生成/评估全流程） |
| T14 | Streamlit Web 界面 | 五 | T13 | `app.py`（上传、选接口、生成、展示、导出） |
| T15 | 端到端集成测试与示例数据校验 | 六 | T13 | 离线集成测试（Fake Embedding + Fake LLM + 临时 Chroma） |
| T16 | README、文档与交付清理 | 六 | T14、T15 | README、docs、密钥与存储目录检查、Git 初始化 |

---

## 4. 任务详细说明

### T01 — 项目骨架、依赖管理与配置加载

- **任务名称**：建立项目工程骨架、依赖管理与统一配置读取。
- **任务目标**：让项目先「站得起来」——有规范的包结构、可复现的依赖、能读取环境变量的配置模块，并且测试框架从一开始就跑得通。这是所有后续任务的公共地基。
- **主要工作内容**：
  1. 验证本机 Python 版本为 3.11（不满足则先安装/切换）。
  2. 创建虚拟环境 `.venv`，并配置 `.gitignore`（忽略 `.venv/`、`.env`、`storage/chroma_db/`、`__pycache__/`、`.pytest_cache/`、`.idea/` 等）。
  3. 创建 `pyproject.toml`：声明包名 `ai-api-test-platform`、Python 版本要求、`[project]` 依赖清单（pydantic、PyYAML、openapi-spec-validator、sentence-transformers、chromadb、openai、python-dotenv、streamlit）、pytest 配置（`testpaths`、根导入路径）。
  4. 执行 `pip install -e ".[dev]"` 完成 editable install，保证 `from ai_api_test_platform.config import ...` 在任何目录都能导入。
  5. 创建 `src/ai_api_test_platform/__init__.py` 与 `config.py`：用 `python-dotenv` 读取 `.env`，集中提供 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`BGE_MODEL_NAME`、`CHROMA_PERSIST_DIR`、`RAG_TOP_K`、`LLM_TIMEOUT_SECONDS` 等配置；路径类配置基于项目根目录解析（不要依赖启动时的工作目录）。
  6. 创建 `.env.example`（只含占位值，不含真实密钥）。
  7. 移除或替换与项目无关的 PyCharm 样例 `main.py`。
- **涉及模块或文件**：
  - 新增：`pyproject.toml`、`requirements.txt`（可选，作为 pip 兼容快照）、`.gitignore`、`.env.example`、`src/ai_api_test_platform/__init__.py`、`src/ai_api_test_platform/config.py`、`tests/__init__.py`、`tests/unit/__init__.py`、`tests/unit/test_config.py`
  - 修改/移除：`main.py`
- **前置依赖**：无（项目起点）。
- **完成标准**：
  1. `pytest` 可以运行且至少有一个 smoke 测试通过（如验证 config 能读取默认值）。
  2. 在项目根目录之外的目录也能正确 `import ai_api_test_platform`（editable install 生效）。
  3. `.env.example` 覆盖规划中的全部变量名，且不含真实密钥；`.gitignore` 覆盖敏感/生成文件。
- **测试方式**：编写 `tests/unit/test_config.py`，用临时 `.env` 或环境变量覆盖的方式验证默认值与读取结果；运行 `pytest -q` 通过。

---

### T02 — Pydantic 数据模型定义

- **任务名称**：定义全项目统一的 Pydantic v2 数据模型。
- **任务目标**：在写任何业务逻辑之前，先把「接口、规则、检索结果、用例、评估报告」的数据结构固定下来，作为各模块之间传递的「契约」，避免后续各模块各写一套字段。
- **主要工作内容**：
  1. `api_schema.py`：`ApiParameter`、`ApiOperation`（字段见 PROJECT_PLAN §5.1/5.2）。
  2. `rule_schema.py`：`BusinessRule`、`RetrievedRule`（§5.3/5.4）。
  3. `testcase_schema.py`：`TestCase`（§5.5），明确 `scenario_type` 与 `evidence_status` 的枚举取值。
  4. `evaluation_schema.py`：`EvaluationReport` 及其检查项结构（§5.6）。
  5. 为必填字段、可选字段、默认值、枚举约束加上明确的类型与校验。
  6. 确定 `rule_id` 的稳定生成规则（由文件标识 + 章节 + 片段序号/内容哈希组合，不能用随机 UUID），并在模型注释或辅助函数中固定下来——这一规则直接决定 T08 评测集能否对齐。
- **涉及模块或文件**：
  - 新增：`src/ai_api_test_platform/schemas/__init__.py`、`schemas/api_schema.py`、`schemas/rule_schema.py`、`schemas/testcase_schema.py`、`schemas/evaluation_schema.py`、`tests/unit/test_schemas.py`
- **前置依赖**：T01。
- **完成标准**：
  1. 所有模型可被导入并可实例化/校验。
  2. 非法字段（如错误的 `scenario_type`、缺失必填字段）会抛出校验错误。
  3. `rule_id` 生成规则已明确且可用同一份规则稳定复现。
- **测试方式**：`tests/unit/test_schemas.py` 覆盖：合法样例构造成功、非法枚举被拒绝、默认值生效、`rule_id` 稳定性（同输入两次生成结果一致）。

---

### T03 — OpenAPI 解析与接口标准化

- **任务名称**：解析 OpenAPI JSON/YAML 并标准化为 `ApiOperation`。
- **任务目标**：把上传的接口文档从「一堆 dict」变成结构化的接口操作列表，供检索、生成和评估共同使用。这是「OpenAPI 结构化解析」与「业务规则 RAG」两种数据处理方式区分的关键。
- **主要工作内容**：
  1. 读取 JSON/YAML 为 Python dict（用 PyYAML + JSON）。
  2. 用 `openapi-spec-validator` 做格式校验；校验与业务解析分开。
  3. 遍历 `paths`，提取每个 method 的 `operation_id`、`path`、`summary`、`description`、`parameters`、`requestBody`、`responses`，输出 `ApiOperation`。
  4. 处理 `operation_id` 缺失时用 `method + path` 生成；`source_ref` 形如 `paths./api/users.post`。
  5. 第一版支持文档内本地 `$ref` 解析；外部文件/URL 引用明确报错，不静默丢数据。
  6. 创建示例 `data/examples/openapi/user_api.yaml`（覆盖 GET/POST/PUT/DELETE、path/query 参数、requestBody、枚举与约束），作为后续所有演示的固定样例。
- **涉及模块或文件**：
  - 新增：`src/ai_api_test_platform/ingestion/__init__.py`、`ingestion/openapi_parser.py`、`data/examples/openapi/user_api.yaml`、`tests/unit/test_openapi_parser.py`
- **前置依赖**：T02。
- **完成标准**：
  1. 示例 `user_api.yaml` 能被解析为若干 `ApiOperation`，字段与文档一致。
  2. 缺 `operation_id`、非法文档、缺字段等情况有明确处理或清晰报错。
  3. 单元测试通过，且解析结果可直接被后续模块消费。
- **测试方式**：`test_openapi_parser.py` 覆盖：正常文档、YAML/JSON 两种格式、缺 `operation_id` 自动生成、参数位置与约束提取、`$ref` 解析、非法文档报错。

---

### T04 — 业务规则文档加载与规则切分

- **任务名称**：加载 Markdown/TXT 业务规则并做规则感知切分。
- **任务目标**：把分散在需求资料里的业务规则提取为「一条规则一个片段」的 `BusinessRule`，带上来源文件、章节、序号和稳定的 `rule_id`，为 RAG 建库提供输入。
- **主要工作内容**：
  1. `document_loader.py`：读取 `.md` / `.txt`，返回原始文本与文件元信息（文件名、内容哈希）。
  2. `rule_chunker.py`：优先按 Markdown 标题识别章节；按列表项、编号规则、独立段落切分为规则单元；跨行语义连续的规则合并；超长段落按句子/长度再拆并保留父规则标识。
  3. 为每条规则生成稳定 `rule_id`、`source_file`、`section`、`chunk_index`、`source_locator`、`document_hash`（规则与 T02 固定）。
  4. 创建示例 `data/examples/business_rules/user_business_rules.md`，与 `user_api.yaml` 的接口相互对应，覆盖正常、边界、业务规则等场景，并预留「资料未说明预期行为」的例子（用于演示待确认标记）。
- **涉及模块或文件**：
  - 新增：`ingestion/document_loader.py`、`ingestion/rule_chunker.py`、`data/examples/business_rules/user_business_rules.md`、`tests/unit/test_document_loader.py`、`tests/unit/test_rule_chunker.py`
- **前置依赖**：T02。
- **完成标准**：
  1. Markdown 与 TXT 都能加载并切分为规则片段。
  2. 每条规则含稳定 `rule_id` 与来源元数据，同文件重复切分结果稳定。
  3. 空文件、无标题、纯段落等边界情况不崩溃且有合理行为。
- **测试方式**：`test_document_loader.py` 与 `test_rule_chunker.py` 覆盖：标题/列表/编号/段落切分、跨行合并、超长再拆、来源字段保留、空文件处理、`rule_id` 稳定性。

---

### T05 — Embedding 服务（抽象 + Fake + BGE）

- **任务名称**：封装 Embedding 服务，支持依赖注入 Fake 与真实 BGE。
- **任务目标**：把「文本 → 向量」封装成可替换的服务，测试用 Fake（不下载模型、不依赖 PyTorch），演示用真实 BGE。这是保证离线测试的关键。
- **主要工作内容**：
  1. 定义统一的 Embedding 接口（如 `embed(texts: list[str]) -> list[list[float]]` 或返回 ndarray）。
  2. `FakeEmbedding`：返回确定性的小维度向量（便于测试与集成测试），维度固定且可配置。
  3. `BgeEmbedding`：用 `sentence-transformers` 加载 `BAAI/bge-small-zh-v1.5`，CPU 推理；首次运行会下载模型（在演示时执行，测试不触发）。
  4. 统一文档向量与 Query 向量的模型与预处理方式。
  5. 由 `config.py` 的 `BGE_MODEL_NAME` 控制模型名，不硬编码。
- **涉及模块或文件**：
  - 新增：`src/ai_api_test_platform/rag/__init__.py`、`rag/embedding_service.py`、`tests/unit/test_embedding_service.py`
- **前置依赖**：T01、T02。
- **完成标准**：
  1. FakeEmbedding 输出数量与输入数量一致、维度固定。
  2. BGE 服务类能正确加载模型并返回向量（可在 T15 集成测试前先手工验证一次 CPU 推理耗时）。
  3. 调用方可通过注入 Fake 完成单元测试，无需真实模型。
- **测试方式**：`test_embedding_service.py` 用 FakeEmbedding 验证数量/维度/异常处理；真实 BGE 仅手工验证（不放进 pytest 默认路径，避免 CI/首次运行卡在模型下载）。

---

### T06 — ChromaDB 向量存储

- **任务名称**：实现 ChromaDB 本地持久化向量存储（写入侧）。
- **任务目标**：把规则文本、向量与元数据写入本地 `PersistentClient`，支持按文档重建/upsert，避免重复索引。
- **主要工作内容**：
  1. 初始化 `PersistentClient`（路径来自 `CHROMA_PERSIST_DIR`，基于项目根目录解析）。
  2. 定义 collection，保存 `rule_id`、`source_file`、`section`、`document_hash` 等 metadata。
  3. 实现 `add_rules` / `upsert`：写入文本、向量、元数据。
  4. 实现按 `document_hash` 清理旧记录后重建，或通过 `rule_id` 稳定 upsert 防重复。
  5. 封装为独立类，便于后续 Retriever 复用与测试注入。
- **涉及模块或文件**：
  - 新增：`rag/vector_store.py`、`tests/unit/test_vector_store.py`
- **前置依赖**：T02、T05。
- **完成标准**：
  1. 用 FakeEmbedding + 临时 Chroma 目录即可写入并查询到记录。
  2. 重复写入同一文档不会产生重复记录（通过 upsert 或清理验证）。
  3. metadata（`source_file`、`section`、`document_hash`、`rule_id`）能正确保存并读回。
- **测试方式**：`test_vector_store.py` 用 `tmp_path` 作为持久化目录，验证写入、upsert 去重、metadata 读回、空库查询行为。

---

### T07 — 检索器（Query 构造 + Top-K）

- **任务名称**：实现接口 Query 构造与 Top-K 规则检索。
- **任务目标**：根据用户选择的目标接口构造检索 Query，编码后从向量库取回 Top-K 相关规则，组装成带来源、排名与距离的 `RetrievedRule`。
- **主要工作内容**：
  1. `build_query(operation)`：组合 `method`、`path`、`summary`、`description`、关键参数名与说明，形成一段检索文本。
  2. 用 Embedding 服务编码 Query。
  3. 调用 ChromaDB 执行 Top-K 检索（`RAG_TOP_K` 默认 3，可配置）。
  4. 组装 `RetrievedRule`（含 `rank`、`distance`），保留原始距离语义，不转成概率/百分制。
  5. 空库/无结果时返回明确状态（如空列表 + 提示），不编造规则。
- **涉及模块或文件**：
  - 新增：`rag/retriever.py`、`tests/unit/test_retriever.py`
- **前置依赖**：T05、T06。
- **完成标准**：
  1. 对示例规则库，能为某个接口检索到 Top-K 规则，且结果带来源、排名、距离。
  2. Query 由接口关键字段组成，且文本可读。
  3. 空库不报错，返回空结果。
- **测试方式**：`test_retriever.py` 用 FakeEmbedding + 临时库，先写入少量已知规则，再检索并断言返回数量、来源字段、排名顺序（用可控的 Fake 向量保证顺序可预期）。

---

### T08 — RAG 检索评测（Hit@K / Recall@K）

- **任务名称**：建立固定检索评测集并计算 Hit@K、Recall@K。
- **任务目标**：用 10–20 条人工标注的小型评测集，客观度量简单向量检索的效果，替代「RAG 效果不错」这种主观说法。
- **主要工作内容**：
  1. 创建 `data/evaluation/retrieval_dataset.json`：每条含 `query`（或 `api_operation_id`）、`expected_rule_ids`（人工标注的相关规则 ID）。
  2. 实现 `retrieval_evaluator.py`：对每条评测数据执行检索，计算 **Hit@K**（Top-K 命中至少一条相关规则的 Query 占比）与 **Recall@K**（每条 Query 命中相关规则数 / 标注相关规则总数，再平均）。
  3. 输出逐条结果与汇总指标。
  4. 评测集的 `expected_rule_ids` 必须与 T04 切分产出的 `rule_id` 一致（规则已在 T02 固定）。
- **涉及模块或文件**：
  - 新增：`src/ai_api_test_platform/evaluation/__init__.py`、`evaluation/retrieval_evaluator.py`、`data/evaluation/retrieval_dataset.json`、`tests/unit/test_retrieval_evaluator.py`
- **前置依赖**：T04、T07。
- **完成标准**：
  1. 评测集可加载，包含 10–20 条数据且 `expected_rule_ids` 真实存在。
  2. Hit@K、Recall@K 计算结果与人工手算样例一致。
  3. 结果明确说明样本量小、不代表通用行业效果。
- **测试方式**：`test_retrieval_evaluator.py` 用已知的「检索结果 vs 标注结果」样例验证 Hit@K/Recall@K 数值正确；再用 Fake 链路跑一遍完整评测集确保能出汇总结果。

---

### T09 — DeepSeek LLM Client

- **任务名称**：封装独立、可 Mock 的 DeepSeek LLM 客户端。
- **任务目标**：把模型调用与业务逻辑解耦，统一处理配置、请求、响应与异常，且测试时不产生真实 API 费用。
- **主要工作内容**：
  1. 用 OpenAI 兼容 SDK 封装 `LLMClient`：读取 API Key、Base URL、Model、超时等配置。
  2. 提供 `generate(messages) -> str`（或结构化返回），处理超时、认证失败(401)、余额不足(402)、限流(429)、服务端错误(5xx)、空响应等异常。
  3. 记录必要日志，但绝不记录 API Key。
  4. 设计成可注入 Fake/Mock，供 T11 与集成测试离线使用。
  5. 有限重试（可配置次数），避免无休止重试产生费用。
- **涉及模块或文件**：
  - 新增：`src/ai_api_test_platform/generation/__init__.py`、`generation/llm_client.py`、`tests/unit/test_llm_client.py`
- **前置依赖**：T01。
- **完成标准**：
  1. 通过 Mock SDK/HTTP 响应覆盖成功与各异常分支，测试不调用真实 API。
  2. 错误信息对用户清晰（如区分 401 与 402）。
  3. 配置项全部来自 `config.py`，代码里不写死模型 ID。
- **测试方式**：`test_llm_client.py` 用 Mock 覆盖：成功返回、超时、401、402、429、空响应、非法响应、重试次数限制、不泄露 Key。

---

### T10 — Prompt Builder

- **任务名称**：组装接口 + 检索规则 + 生成约束的 Prompt。
- **任务目标**：只把当前任务需要的信息放进 Prompt，明确 JSON 输出结构与「不得编造」的约束，是控制生成质量与 Token 消耗的关键。
- **主要工作内容**：
  1. 组装目标 `ApiOperation` 的结构化信息。
  2. 组装本次检索得到的业务规则及其 `rule_id`。
  3. 声明期望场景类型（normal/missing/invalid_type/boundary/business_rule）。
  4. 提供输出 JSON 字段定义与结构样例（明确输出为 **`list[TestCase]`**，而非单个对象）。
  5. 写入关键约束：不得编造接口参数、业务规则、状态码或精确错误信息；无依据时标记 `needs_confirmation`/`assumption`；只能引用提供的 `rule_id`。
- **涉及模块或文件**：
  - 新增：`generation/prompt_builder.py`、`tests/unit/test_prompt_builder.py`
- **前置依赖**：T02、T03、T07。
- **完成标准**：
  1. Prompt 中完整包含接口信息、规则与 `rule_id`、场景类型、JSON 结构说明、防幻觉约束。
  2. 可单元测试验证「接口信息与规则来源是否都进入 Prompt、约束是否包含」。
- **测试方式**：`test_prompt_builder.py` 构造最小 `ApiOperation` + `RetrievedRule`，断言关键字段（如某个参数名、某条 `rule_id`、约束关键字）出现在输出文本中。

---

### T11 — 测试用例生成器

- **任务名称**：调用 LLM 生成并解析为 `TestCase` 列表。
- **任务目标**：把模型输出从「文本」变成「通过 Pydantic 校验的结构化用例对象」，并妥善处理 JSON 解析失败。
- **主要工作内容**：
  1. 组合 Prompt Builder + LLM Client，发起生成请求。
  2. 解析 JSON 输出为 `list[TestCase]`。
  3. 用 Pydantic 校验；结构不合法时返回明确错误。
  4. 实现有限次数重试（如 1 次），并限制 `max_tokens` 避免 JSON 截断。
  5. 处理空响应、非 JSON、截断、字段缺失等异常。
- **涉及模块或文件**：
  - 新增：`generation/testcase_generator.py`、`tests/unit/test_testcase_generator.py`
- **前置依赖**：T02、T09、T10。
- **完成标准**：
  1. 用 Fake LLM（返回固定 JSON）能离线产出合法 `list[TestCase]`。
  2. 非法 JSON / 缺字段 / 非数组输出会被捕获并给出清晰错误。
  3. 重试次数受控，不会无限制调用。
- **测试方式**：`test_testcase_generator.py` 用 Fake LLM 覆盖：合法输出、非法 JSON、字段缺失、非数组、截断、重试一次后成功等分支。

---

### T12 — 测试用例质量评估器

- **任务名称**：实现确定性规则评估（接口/参数/场景/引用/未知行为）。
- **任务目标**：不靠另一个 LLM 主观打分，而是用代码规则检查用例的接口匹配、参数结构、场景覆盖、依据引用与未知行为标记，输出可解释的分项报告。
- **主要工作内容**：
  1. 接口匹配：`endpoint`+`method` 是否存在于解析后的 `ApiOperation` 集合。
  2. 参数结构：`request_data` 的参数名是否存在，并区分 path/query/body 位置。
  3. 参数类型与约束：normal 场景符合约束；invalid_type/boundary 等负向用例允许故意违反约束，不能误判。
  4. 场景覆盖：统计适用场景是否覆盖，不适用类别标 N/A。
  5. 依据引用：`source_refs` 是否真实存在于 OpenAPI 来源或本次可用规则中，不允许伪造 `rule_id`。
  6. 未知行为：缺少依据时是否已标记 `needs_confirmation`/`assumption`。
  7. 输出 `EvaluationReport`（检查项、覆盖统计、evidence 统计、warnings、overall_status）。
- **涉及模块或文件**：
  - 新增：`evaluation/quality_evaluator.py`、`tests/unit/test_quality_evaluator.py`
- **前置依赖**：T03、T07、T11。
- **完成标准**：
  1. 正向样例全部通过或正确判定。
  2. 负向样例（接口不存在、参数位置错、伪造 rule_id、负向用例故意非法）不误判。
  3. 报告含分项检查、覆盖统计与 evidence 统计。
- **测试方式**：`test_quality_evaluator.py` 覆盖：接口匹配、参数位置、类型约束、负向用例豁免、伪造引用识别、未知行为标记、覆盖统计。

---

### T13 — Pipeline 流程编排

- **任务名称**：串联索引、检索、生成、评估的完整 Pipeline。
- **任务目标**：提供一个清晰的编排层，把各模块按固定流程组织起来，供 UI 与集成测试调用，不承载细节业务逻辑。
- **主要工作内容**：
  1. 实现「索引」流程：加载业务文档 → 切分 → 向量化 → 写入 Chroma。
  2. 实现「生成」流程：解析 OpenAPI → 选接口 → 构造 Query → 检索 → 组装 Prompt → 生成 → 解析用例 → 评估 → 汇总结果。
  3. 提供清晰的输入/输出对象（如 `PipelineResult`：接口信息、检索规则、用例、评估报告）。
  4. 允许注入 Fake Embedding / Fake LLM / 临时 Chroma 目录，便于集成测试。
  5. 检索评测流程（调用 T08）也通过 Pipeline 或独立入口可运行。
- **涉及模块或文件**：
  - 新增：`src/ai_api_test_platform/services/__init__.py`、`services/pipeline.py`
- **前置依赖**：T03、T04、T07、T08、T11、T12。
- **完成标准**：
  1. 用 Fake 组件离线跑通「文档 → 索引 → 选接口 → 检索 → 生成 → 评估」完整闭环。
  2. 流程结果可序列化/展示，包含检索规则、用例与评估报告。
- **测试方式**：初版可用一个冒烟级测试（Fake 链路）验证端到端跑通；正式的集成测试在 T15 补充完整。

---

### T14 — Streamlit Web 界面

- **任务名称**：实现 Streamlit 演示界面。
- **任务目标**：让用户能从页面完成一次完整演示：上传文档 → 建库 → 选接口 → 生成 → 查看检索/用例/评估 → 导出 JSON。
- **主要工作内容**：
  1. `app.py`：文件上传（OpenAPI + 业务规则）、建库按钮、接口选择（path + method 下拉）、生成按钮、结果展示（接口信息、检索规则、用例表格、评估报告）、JSON 下载。
  2. 使用 Session State 缓存结果，避免 Streamlit 重跑脚本时重复触发昂贵的 LLM 调用；生成仅由用户点击按钮触发。
  3. 复用 Pipeline，不在 UI 中写向量检索或 Prompt 业务逻辑。
  4. 关键资源（Embedding 模型、LLM Client、Chroma）做会话级缓存，避免重复加载。
- **涉及模块或文件**：
  - 新增：`app.py`（根目录）
  - 可能调整：`services/pipeline.py` 的接口，以适配 UI 的输入输出（待实现时确认）
- **前置依赖**：T13。
- **完成标准**：
  1. 从页面可完成一次完整演示流程并导出 JSON。
  2. 导出文件可再次被解析。
  3. 页面重跑不会重复调用 LLM（通过按钮 + Session State 验证）。
- **测试方式**：第一版以手动演示验证为主（见 T16 的演示清单）；如引入 Streamlit 官方 `AppTest` 做轻量冒烟测试则更好，但不强求。

---

### T15 — 端到端集成测试与示例数据校验

- **任务名称**：离线端到端集成测试 + 示例数据一致性校验。
- **任务目标**：用 Fake Embedding + Fake LLM + 临时 Chroma 目录，不联网、不下载模型、不花 API 费用，验证完整 Pipeline 与各模块协作正确。
- **主要工作内容**：
  1. 在 `tests/conftest.py` 提供公共 fixtures：FakeEmbedding、FakeLLM、临时 Chroma 目录、示例 OpenAPI/业务文档加载。
  2. 编写集成测试：完整索引 + 检索 + 生成 + 评估链路；验证输出包含检索规则、合法用例与评估报告。
  3. 校验示例数据一致性：`user_api.yaml`、`user_business_rules.md`、`retrieval_dataset.json` 三者的接口/规则 ID 能对齐（评测集引用的 rule_id 真实存在）。
  4. 确保默认测试路径不触发真实 DeepSeek API、不触发 BGE 模型下载。
- **涉及模块或文件**：
  - 新增：`tests/conftest.py`、`tests/integration/test_pipeline.py`、`tests/integration/test_end_to_end.py`
- **前置依赖**：T13。
- **完成标准**：
  1. 离线环境下 `pytest` 全绿（`pytest -q` 不联网、不下载模型）。
  2. 集成测试能跑通端到端闭环，并断言关键结果字段存在。
- **测试方式**：运行 `pytest -q` 验证全部单测 + 集成测试通过；在无网络/无 API Key 环境下应同样通过。

---

### T16 — README、文档与交付清理

- **任务名称**：补齐 README 与文档，完成交付前清理。
- **任务目标**：让项目「开箱可复现」，并作为求职作品集可展示、可被面试官照着跑起来。
- **主要工作内容**：
  1. 编写 `README.md`：项目简介、功能、架构图、安装步骤（建 venv、装依赖、配 `.env`）、运行 Streamlit、跑 pytest、手动演示步骤、目录说明。
  2. 编写 `docs/architecture.md`（架构与数据流）、`docs/evaluation.md`（评估维度与边界）、`docs/demo_guide.md`（演示脚本与讲解要点）。
  3. 检查并确认：`.env` 不在 Git 跟踪内、`storage/chroma_db/` 不提交、无真实 API Key 泄露。
  4. 初始化 Git（如尚未初始化），做首次提交，保留阶段性提交记录。
  5. 可选手动演示验证：用示例数据完整跑一遍，导出 JSON 并确认可重新读取（见 PROJECT_PLAN §11.3）。
- **涉及模块或文件**：
  - 新增：`README.md`、`docs/architecture.md`、`docs/evaluation.md`、`docs/demo_guide.md`
  - 修改：`.gitignore` 如需补充
- **前置依赖**：T14、T15。
- **完成标准**：
  1. 新环境按 README 可安装依赖并启动项目。
  2. `pytest -q` 通过。
  3. 无密钥、无生成数据库文件进入版本控制。
  4. 完成一次真实数据手动演示（检索 + 真实 LLM 生成 + 评估 + 导出）。
- **测试方式**：手动按 README 全流程走一遍；`git status` 确认无敏感/生成文件；`pytest -q` 确认通过。

---

## 5. 关键依赖关系

### 5.1 必须严格按顺序执行（强依赖链）

```
T01 → T02 → T03 → T10/T12（接口模型）
T01 → T02 → T04 → T08（规则切分与评测对齐）
T02 → T05 → T06 → T07 → T08 → T13（RAG 链路）
T01 → T09 → T11 → T12 → T13（LLM 链路）
T13 → T14 → T16；T13 → T15 → T16
```

主线串行路径：**T01 → T02 → T03 → T04 → T05 → T06 → T07 → T08 → T09 → T10 → T11 → T12 → T13 → T14 → T15 → T16**。

### 5.2 相对独立、可并行/灵活安排的支线

- **T05（Embedding）** 与 **T03/T04（解析）** 只依赖 T02，理论上可在 T03/T04 之后、T06 之前随时进行，不必等 T08。
- **T09（LLM Client）** 只依赖 T01，可在 RAG 阶段（T05–T08）期间并行准备。
- **T12（质量评估）** 与 RAG 阶段（T05–T08）无直接数据耦合，但为了循序渐进，仍建议按主线顺序完成。
- **T08（检索评测）** 依赖 T07 完成后才能运行；其数据集内容可与 T04 的示例规则文档并行设计（但需等 T04 的 rule_id 规则定稿后最终对齐）。

### 5.3 需要特别留意的隐性依赖

1. **rule_id 稳定性贯穿全局**：T02 定规则 → T04 产出 → T06 存储 → T07 检索 → T08 评测标注 → T12 引用校验，全部依赖同一套稳定 ID 规则。T02 必须先把规则定死，后续任务不得改变。
2. **示例数据三件套必须对齐**：`user_api.yaml`（T03）、`user_business_rules.md`（T04）、`retrieval_dataset.json`（T08）要围绕同一批接口与规则设计，否则集成测试与评测会失配。
3. **输出结构约定**：LLM 输出应为 `list[TestCase]`（T10/T11），后续 T12 评估与 T13 汇总都按列表处理。

---

## 6. 第一个开发任务

### 6.1 为什么应该先做 T01

- 它是唯一无前置依赖的任务，也是所有后续任务的公共地基。
- 通过它一次性解决「包结构、依赖、配置、测试」四件套，避免后续每个任务都要重复踩 import 路径、依赖缺失、`.env` 缺失的坑。
- 对初学者而言，先把「项目能导入、pytest 能跑」建立起来，是后续每个任务都能「完成即验收」的前提。

### 6.2 本次具体应该实现什么

1. 建 `src/ai_api_test_platform/` 包骨架与 `tests/` 目录。
2. 写 `pyproject.toml`（依赖 + pytest 配置）并 `pip install -e .` 完成 editable install。
3. 写 `.gitignore` 与 `.env.example`。
4. 写 `config.py`：用 `python-dotenv` 读取环境变量，集中暴露所有配置项。
5. 写一个 smoke 测试验证「包可导入 + 配置可读取」。
6. 移除/替换与项目无关的 `main.py`。

### 6.3 完成后如何验收

- 在项目根目录执行 `pytest -q`，至少 1 个测试通过。
- 在任意目录执行 `python -c "from ai_api_test_platform.config import get_config; print(get_config())"` 能正常导入并输出配置（密钥不打印真实值）。
- `git status`（或目录检查）确认 `.env`、`.venv` 等已被 `.gitignore` 忽略。

### 6.4 验收通过后下一步做什么

进入 **T02 — Pydantic 数据模型定义**：把接口、规则、用例、评估报告的数据结构固定下来，并定死 `rule_id` 生成规则。

---

## 7. 项目完成标准（V1.0 验收）

V1.0 以「端到端流程可运行」为完成标准，而非「代码写完了」。至少满足以下全部条件，才能视为可运行、可演示、可作为求职作品：

1. **工程可复现**：新环境按 README 建 venv、装依赖、配 `.env` 后即可启动。
2. **离线测试全绿**：`pytest -q` 通过，且默认不联网、不下载模型、不调用真实 LLM API。
3. **输入解析**：示例 OpenAPI（JSON/YAML）可解析为结构化 `ApiOperation`；Markdown/TXT 业务规则可切分为带来源的规则片段。
4. **RAG 建库与检索**：规则向量可写入本地 ChromaDB 并重新加载；能按接口检索 Top-K 规则并展示 ID、内容、来源、排名/距离。
5. **AI 生成**：用有效 DeepSeek Key 可生成通过 JSON 解析与 Pydantic 校验的用例列表。
6. **质量评估**：能输出接口匹配、参数结构、场景覆盖、依据引用、未知行为等分项检查结果。
7. **检索评测**：固定评测集能计算出 Hit@K、Recall@K，并如实说明样本局限。
8. **界面与导出**：从 Streamlit 页面完成一次完整演示（上传 → 建库 → 选接口 → 生成 → 展示 → 导出 JSON），导出文件可再次解析。
9. **交付干净**：无真实 API Key、无生成数据库文件进入版本控制；Git 有阶段性提交。
10. **文档齐全**：README 含安装、运行、测试、演示步骤；`docs/` 含架构、评估、演示说明。

---

## 附：对 PROJECT_PLAN 的调整建议（不扩大范围）

在拆解过程中发现以下小问题，建议在开发中微调，均不新增技术栈或功能：

1. **LLM 输出应是 `list[TestCase]`（数组）**：规划 §5.5 定义了单个 `TestCase`，但生成阶段要覆盖多种场景（§7.2）。建议 T10/T11 明确输出为用例数组，避免「单对象」与「多场景覆盖」矛盾。
2. **`rule_id` 规则需在 T02 立即定死**：规划 §5.3 要求稳定 ID，但未强调它必须贯穿到评测集。若 T02 不固化规则，T08 的 `expected_rule_ids` 会对不齐，导致评测集失效。
3. **统一依赖声明方式**：规划 §9 同时出现 `requirements.txt` 与 src 布局（需要 editable install）。建议以 `pyproject.toml` 为唯一依赖来源（含 pytest 配置），`requirements.txt` 作为可选 pip 快照，避免两处不一致。
4. **示例文档优先 OpenAPI 3.0.x**：`openapi-spec-validator` 对 3.1 支持不完整。建议示例用 3.0.x 保证校验通过；对 3.1 解析失败给出清晰提示，不静默跳过。
5. **相对路径统一按项目根解析**：`.env.example` 中 `CHROMA_PERSIST_DIR=./storage/chroma_db` 依赖启动时工作目录。建议在 `config.py` 中用 `pathlib` 相对项目根解析，避免换目录启动找不到库。
6. **`request_body`/`responses` 定位为「Schema 摘要」**：规划用 `dict` 承载，第一版可保持，但需在 `schemas` 注释里明确是「摘要」而非完整解析，避免后续误当完整模型使用。
