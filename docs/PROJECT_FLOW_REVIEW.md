# 项目整体复盘（截至 T04）

> 本文基于 `D:\PythonProject\ai-api-test-platform` 的**当前实际代码**整理，不是照抄开发计划。
> 只描述已经实现并验证过的 T01–T04；尚未开发的功能会明确标注「规划中 / 未实现」。
> 生成时间：2026-11-22

---

## 1. 当前完成度

| 任务 | 内容 | 状态 |
|---|---|---|
| T01 | 项目骨架、依赖、配置、pytest 基础 | ✅ 已实现、测试通过、已提交 |
| T02 | Pydantic 数据模型（6 个核心模型 + 枚举） | ✅ 已实现、测试通过、已提交 |
| T03 | OpenAPI 3.x 解析（YAML/JSON、`$ref`、参数/请求体/响应） | ✅ 已实现、测试通过、**尚未提交** |
| T04 | 业务文档加载 + 规则切分（Markdown/TXT、长文本重叠切分） | ✅ 已实现、测试通过、**尚未提交** |
| T05–T08 | Embedding、ChromaDB、检索、检索评测 | ⏳ 规划中，未实现 |
| T09–T12 | LLM Client、Prompt、用例生成、质量评估 | ⏳ 规划中，未实现 |
| T13–T16 | Pipeline、Streamlit、集成测试、交付文档 | ⏳ 规划中，未实现 |

**当前测试总数：82 项，全部通过（`pytest -q` 退出码 0）。**

> 说明：T03/T04 的文件是新增的未跟踪文件；按约定等你验收后再提交 Git。

---

## 2. 整体架构

### 2.1 分层说明

项目按「展示 / 编排 / 核心能力 / 基础支撑 / 测试」五层组织。**目前只实现了基础支撑层和核心能力层中的输入解析部分**，其余是规划中的目标架构。

| 层 | 模块 | 职责 | 当前状态 |
|---|---|---|---|
| 展示层 | `app.py`（Streamlit） | 上传文件、选接口、触发生成、展示与导出 | 未实现（T14） |
| 编排层 | `services/pipeline.py` | 串联索引、检索、生成、评估的完整流程 | 未实现（T13） |
| 核心能力层 | `ingestion` | OpenAPI 解析、业务文档加载、规则切分 | ✅ T03/T04 |
| 核心能力层 | `rag` | BGE 向量化、ChromaDB 存储、Top-K 检索 | 未实现（T05–T07） |
| 核心能力层 | `generation` | DeepSeek 调用、Prompt 组装、用例生成 | 未实现（T09–T11） |
| 核心能力层 | `evaluation` | 检索指标、用例质量规则检查 | 未实现（T08/T12） |
| 基础支撑层 | `schemas` | 全项目统一的数据契约（Pydantic 模型） | ✅ T02 |
| 基础支撑层 | `config` | 从环境变量读取 DeepSeek/BGE/Chroma/RAG 配置 | ✅ T01（目前主要由测试使用，后续 T05/T09 会消费） |
| 测试层 | `tests/unit` | 对已实现模块做离线单元测试 | ✅ 82 项 |

### 2.2 整体架构图

```mermaid
flowchart TB
    subgraph L1["展示层（规划中）"]
        APP["app.py / Streamlit（T14）"]
    end

    subgraph L2["编排层（规划中）"]
        PIPE["services/pipeline.py（T13）"]
    end

    subgraph L3["核心能力层"]
        ING["ingestion 输入解析<br/>T03 OpenAPI / T04 规则切分（已实现）"]
        RAG["rag 向量检索<br/>T05–T07（规划中）"]
        GEN["generation 用例生成<br/>T09–T11（规划中）"]
        EVAL["evaluation 质量评估<br/>T08 / T12（规划中）"]
    end

    subgraph L4["基础支撑层（已实现）"]
        SCH["schemas 数据模型（T02）"]
        CFG["config 配置管理（T01）"]
    end

    subgraph L5["测试层（已实现）"]
        UT["tests/unit<br/>82 项离线测试"]
    end

    APP --> PIPE
    PIPE --> ING
    PIPE --> RAG
    PIPE --> GEN
    PIPE --> EVAL
    ING --> SCH
    RAG --> SCH
    GEN --> SCH
    EVAL --> SCH
    CFG -.-> RAG
    CFG -.-> GEN
    CFG -.-> EVAL
    CFG -.-> APP
    UT -.-> ING
    UT -.-> SCH
    UT -.-> CFG

    classDef done fill:#d4edda,stroke:#28a745,color:#1b5e20;
    classDef todo fill:#f8f9fa,stroke:#adb5bd,stroke-dasharray: 5 5,color:#6c757d;
    class ING,SCH,CFG,UT done;
    class APP,PIPE,RAG,GEN,EVAL todo;
```

> 图中的实线表示**已经存在或规划中的调用方向**；绿色为已实现，灰色虚线框为未实现。
> 注意：当前 `ingestion` 并不依赖 `config`，`config` 是给后续 RAG/LLM/UI 预留的。

---

## 3. 运行流程（当前已实现部分）

### 3.1 当前能做什么

目前项目**还没有端到端的 Web 流程**，也没有 RAG/LLM。当前真正可运行的，是两条互相独立的「输入解析」链：

1. **OpenAPI 解析链**：OpenAPI 文件 → `list[ApiOperation]`
2. **业务规则切分链**：业务文档 → `list[BusinessRule]`

这两条链目前通过函数调用和 pytest 验证，还没有被 Pipeline 串起来。

### 3.2 运行流程图

```mermaid
flowchart TD
    A["OpenAPI 文件<br/>.yaml / .json"] --> B["load_openapi_file<br/>读取为 dict"]
    B --> C["validate_openapi_document<br/>版本检查 + openapi-spec-validator"]
    C --> D["extract_operations<br/>遍历 paths / methods"]
    D --> E["list[ApiOperation]<br/>示例文档得到 5 个操作"]

    F["业务文档<br/>.md / .txt"] --> G["load_document"]
    G --> H["clean_text<br/>清 BOM / 换行 / 空行"]
    H --> I["LoadedDocument<br/>text + source_file + document_hash"]
    I --> J["chunk_document"]
    J --> K["list[BusinessRule]<br/>示例文档得到 9 条规则"]

    E -.-> L["后续：T07 检索 / T10 Prompt<br/>（未实现）"]
    K -.-> M["后续：T05 Embedding / T06 向量库<br/>（未实现）"]
```

### 3.3 手动运行当前功能

```python
from ai_api_test_platform.ingestion import parse_openapi_file, load_document, chunk_document

# 1) OpenAPI → ApiOperation 列表
operations = parse_openapi_file("data/examples/openapi/user_api.yaml")
print(len(operations))          # 5

# 2) 业务文档 → BusinessRule 列表
document = load_document("data/examples/business_rules/user_business_rules.md")
rules = chunk_document(document)
print(len(rules))               # 9
```

---

## 4. 数据流（以实际功能为例）

### 4.1 链一：OpenAPI 文档 → `ApiOperation`

**输入**：`data/examples/openapi/user_api.yaml` 中的 `POST /api/users`。

**中间处理**：

1. `load_openapi_file`：读取 YAML，得到 Python `dict`。
2. `validate_openapi_document`：确认是 OpenAPI 3.x，并用 `openapi-spec-validator` 校验结构。
3. `extract_operations`：遍历 `paths` 和 8 个 HTTP 方法。
4. `_build_operation`：合并 Path 级/Operation 级参数、展开 `$ref`、生成 `source_ref`。
5. `ApiOperation` 通过 Pydantic 校验。

**输出**（`createUser` 的核心字段）：

```json
{
  "operation_id": "createUser",
  "path": "/api/users",
  "method": "POST",
  "summary": "创建用户",
  "description": "创建一个新用户",
  "parameters": [],
  "request_body": {
    "required": true,
    "content": {
      "application/json": {
        "type": "object",
        "required": ["username"],
        "properties": {
          "username": {"type": "string", "minLength": 3, "maxLength": 20},
          "age": {"type": "integer", "minimum": 0, "maximum": 120}
        }
      }
    }
  },
  "responses": {
    "201": {
      "description": "创建成功",
      "content": {
        "application/json": {
          "type": "object",
          "properties": {
            "id": {"type": "integer"},
            "username": {"type": "string"},
            "status": {"type": "string", "enum": ["active", "disabled"]}
          }
        }
      }
    },
    "400": {"description": "请求参数错误", "content": {}}
  },
  "source_ref": "paths./api/users.post"
}
```

> 说明：`request_body` / `responses` 是「摘要」，不是完整 OpenAPI 原始对象；`$ref` 已被展开。

### 4.2 链二：业务文档 → `BusinessRule`

**输入**：`data/examples/business_rules/user_business_rules.md`。

**中间处理**：

1. `load_document`：读取 Markdown，`clean_text` 清理空白，计算 `document_hash`。
2. `chunk_document`：`_iter_blocks` 按标题/列表/空行切块。
3. 每个块：长度 ≤ 500 直接成规则；超过 500 按句子拆分并保留 80 字重叠。
4. `_make_rule`：调用 `make_rule_id` 生成稳定 ID，写入来源元数据。

**输出**（示例第 0 条）：

```json
{
  "rule_id": "rule_a6c9dd45b7d3678e",
  "content": "用户名长度必须在 3 到 20 个字符之间。",
  "source_file": "user_business_rules.md",
  "section": "用户注册",
  "chunk_index": 0,
  "source_locator": "line 5",
  "document_hash": "65dad1e23154..."
}
```

### 4.3 两条链的区别

| 对比项 | OpenAPI 链 | 业务规则链 |
|---|---|---|
| 输入 | `.yaml` / `.json` | `.md` / `.txt` |
| 处理方式 | 结构化解析（OpenAPI 规范） | 自然语言切分（标题/列表/段落） |
| 输出 | `ApiOperation`（接口事实） | `BusinessRule`（可检索的规则片段） |
| 是否进 RAG | 否，直接读取 | 是，后续做 Embedding 和检索 |
| 当前用途 | 为 T07/T10/T12 提供接口定义 | 为 T05/T06/T07 提供知识库 |

---

## 5. 文件结构

### 5.1 当前目录树

```text
ai-api-test-platform/
├── pyproject.toml                     # 依赖、打包、pytest 配置
├── .env.example                       # 配置模板（占位值，无真实密钥）
├── .gitignore
├── PROJECT_PLAN.md                    # 项目规划基线
├── DEVELOPMENT_ROADMAP.md             # 可执行任务路线图
├── src/
│   └── ai_api_test_platform/
│       ├── __init__.py                # 包版本号
│       ├── config.py                  # T01：环境变量配置
│       ├── schemas/                   # T02：数据契约
│       │   ├── __init__.py            # 统一导出
│       │   ├── api_schema.py          # ApiOperation / ApiParameter / 枚举
│       │   ├── rule_schema.py         # BusinessRule / RetrievedRule / make_rule_id
│       │   ├── testcase_schema.py     # TestCase / ScenarioType / EvidenceStatus
│       │   └── evaluation_schema.py   # EvaluationReport 及其子结构
│       └── ingestion/                 # T03/T04：输入解析
│           ├── __init__.py            # 统一导出
│           ├── openapi_parser.py      # OpenAPI 解析
│           ├── document_loader.py     # 业务文档加载 + 清理
│           └── rule_chunker.py        # 规则切分 + 重叠
├── data/
│   └── examples/
│       ├── openapi/
│       │   └── user_api.yaml          # 示例接口文档（5 个操作）
│       └── business_rules/
│           └── user_business_rules.md # 示例业务规则（9 条）
├── tests/
│   ├── __init__.py
│   ├── fixtures/
│   │   ├── minimal_api.json           # 最小 JSON OpenAPI
│   │   ├── sample_rules.txt           # TXT 规则样例
│   │   └── empty.txt                  # 空文档样例
│   └── unit/
│       ├── __init__.py
│       ├── test_config.py             # 8 项
│       ├── test_schemas.py            # 28 项
│       ├── test_openapi_parser.py     # 16 项
│       ├── test_document_loader.py    # 10 项
│       └── test_rule_chunker.py       # 20 项
└── docs/
    └── PROJECT_FLOW_REVIEW.md         # 本文
```

### 5.2 重要文件之间的关系

```text
config.py
  └── 被测试直接使用；后续 RAG/LLM/UI 会调用 get_config()

schemas/
  ├── testcase_schema.py ──import──> api_schema.py（复用 HttpMethod）
  ├── evaluation_schema.py ──import──> testcase_schema.py（复用 ScenarioType）
  └── __init__.py 统一导出

ingestion/
  ├── openapi_parser.py ──import──> schemas（ApiOperation 等）
  ├── document_loader.py ──独立──> 只用标准库
  ├── rule_chunker.py ──import──> schemas（BusinessRule / make_rule_id）
  │                    └──import──> document_loader（LoadedDocument）
  └── __init__.py 统一导出

data/examples/*
  └── 被 T03/T04 的测试和手动演示读取
```

### 5.3 规划中、尚未创建的目录

```text
src/ai_api_test_platform/rag/           # T05–T07
src/ai_api_test_platform/generation/    # T09–T11
src/ai_api_test_platform/evaluation/    # T08/T12
src/ai_api_test_platform/services/      # T13
app.py                                  # T14
data/evaluation/                        # T08 检索评测集
storage/chroma_db/                      # 运行时向量库
tests/integration/                      # T15
docs/architecture.md 等                 # T16
README.md                               # T16
```

---

## 6. 关键函数

### 6.1 函数清单

| 模块 | 函数 | 输入 | 输出 | 作用 |
|---|---|---|---|---|
| config | `get_config()` | 无 | `AppConfig` | 读取环境变量并返回配置快照 |
| config | `AppConfig.from_env()` | 无 | `AppConfig` | 实际读取 + 转换 + 校验 |
| config | `_read_str/_read_int/_read_float` | 变量名、默认值 | 对应类型 | 读环境变量并回退默认值 |
| config | `_resolve_path` | 路径字符串 | `Path` | 相对路径按项目根解析 |
| schemas | `make_rule_id` | 文件、章节、序号、正文 | `rule_xxx` | 生成稳定规则 ID |
| openapi_parser | `load_openapi_file` | 文件路径 | `dict` | 读 YAML/JSON |
| openapi_parser | `validate_openapi_document` | `dict` | `None` | 版本检查 + 结构校验 |
| openapi_parser | `extract_operations` | 已校验 `dict` | `list[ApiOperation]` | 遍历路径/方法并标准化 |
| openapi_parser | `parse_openapi_document` | `dict` | `list[ApiOperation]` | 校验 + 提取 |
| openapi_parser | `parse_openapi_file` | 文件路径 | `list[ApiOperation]` | 读文件 + 校验 + 提取 |
| openapi_parser | `_dereference` | 文档、节点 | 解析后的节点 | 解析当前层 `$ref` |
| openapi_parser | `_resolve_local_ref` | 文档、`$ref` | 目标节点 | 按 JSON Pointer 查本地引用 |
| openapi_parser | `_build_parameter` | 文档、原始参数 | `ApiParameter` | 单个参数标准化 |
| openapi_parser | `_collect_parameters` | 文档、Path Item、Operation | `list[ApiParameter]` | 合并并覆盖参数 |
| openapi_parser | `_summarize_request_body` | 文档、requestBody | `dict \| None` | 请求体摘要 |
| openapi_parser | `_summarize_responses` | 文档、responses | `dict` | 响应摘要 |
| openapi_parser | `_build_operation` | 文档、path、method 等 | `ApiOperation` | 组装单个操作 |
| document_loader | `clean_text` | 原始文本 | 清理后文本 | 去 BOM/统一换行/压空行 |
| document_loader | `load_document` | 文件路径 | `LoadedDocument` | 读取 + 清理 + 算哈希 |
| rule_chunker | `chunk_document` | `LoadedDocument`、长度参数 | `list[BusinessRule]` | 切分并生成规则 |
| rule_chunker | `_iter_blocks` | 文本 | 块生成器 | 按标题/列表/空行分块 |
| rule_chunker | `_split_long_text` | 长文本、长度、重叠 | `list[str]` | 超长规则拆分 |
| rule_chunker | `_last_sentence_cut` | 文本、区间 | 切点或 `None` | 找句子边界 |
| rule_chunker | `_make_rule` | 文档、章节、序号等 | `BusinessRule` | 统一构造规则对象 |

### 6.2 调用链

**OpenAPI 解析链：**

```text
parse_openapi_file
  → load_openapi_file
  → parse_openapi_document
      → validate_openapi_document
      → extract_operations
          → _build_operation
              → _collect_parameters
                  → _build_parameter
                      → _dereference
                          → _resolve_local_ref
              → _summarize_request_body
                  → _summarize_content
                      → _dereference
              → _summarize_responses
                  → _summarize_content
                      → _dereference
```

**业务规则链：**

```text
load_document
  → clean_text
  → _document_hash

chunk_document
  → _iter_blocks
  → _make_rule
      → make_rule_id
  → _split_long_text（仅超长规则）
      → _last_sentence_cut
```

### 6.3 几个关键实现点

- **校验与解析分离**：`validate_openapi_document` 只保证格式合法；`extract_operations` 才做业务标准化。两者可以分别调用和测试。
- **`$ref` 只解析当前一层**：够用（参数/请求体/响应用的是顶层 schema），同时避免自引用 schema 无限递归；外部引用明确报错。
- **Path 级参数继承 + Operation 级覆盖**：用 `(name, location)` 作为合并键，Operation 上同名同位置的参数会覆盖 Path 级。
- **规则切分优先结构、再长度**：先按 Markdown 标题/列表/空行切；只有单条规则超过 500 字时，才按句子 + 80 字重叠拆分。
- **重叠只作用于超长规则**：不同规则之间不重叠，避免无关规则混在一起。

---

## 7. 测试体系

### 7.1 测试分布

| 测试文件 | 数量 | 验证内容 |
|---|---|---|
| `test_config.py` | 8 | 包导入、项目根目录、默认值、环境变量覆盖、相对路径解析、非法值报错、密钥不出现在 `repr` |
| `test_schemas.py` | 28 | 6 个模型的正常构造、必填缺失、非法枚举、默认值、路径格式、数值/长度约束、`rule_id` 稳定性、JSON 序列化 |
| `test_openapi_parser.py` | 16 | YAML/JSON 读取、5 个操作解析、参数/约束/枚举、Path 级参数继承与覆盖、`$ref`、缺 `operationId`、各类异常 |
| `test_document_loader.py` | 10 | Markdown/TXT 加载、空文件、不支持后缀、BOM/换行/空行清理、哈希稳定 |
| `test_rule_chunker.py` | 20 | 标题章节、列表/编号规则、多行合并、段落分段、超长拆分、重叠、`chunk_index`/`rule_id`/来源元数据、边界参数 |

**合计：82 项。**

### 7.2 运行方式

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

测试特点：

- 全部离线，不调用网络、真实接口或 LLM；
- OpenAPI 用仓库内固定样例和 fixture；
- 业务文档用仓库内 `.md`/`.txt` fixture；
- 不依赖 `tmp_path`（本机沙箱临时目录不可写，已规避）。

### 7.3 尚未覆盖的部分

- RAG（Embedding、ChromaDB、Top-K 检索）——未实现；
- 检索评测（Hit@K / Recall@K）——未实现；
- LLM 调用、Prompt、用例生成——未实现；
- 质量评估——未实现；
- Pipeline 集成测试和端到端演示——未实现（T15）。

---

## 8. 已实现 vs 规划中（速查）

### ✅ 已实现（可以运行、有测试）

- 项目工程骨架、依赖管理、editable install；
- 环境变量配置（DeepSeek/BGE/Chroma/RAG）；
- 6 个 Pydantic 数据模型及枚举；
- OpenAPI 3.x 解析（YAML/JSON、内部 `$ref`、参数/请求体/响应）；
- 业务文档加载与清理（Markdown/TXT）；
- 规则感知切分 + 超长规则重叠拆分 + 稳定 `rule_id`。

### ⏳ 规划中（尚未实现，不要对外说已完成）

- Embedding 服务、ChromaDB 向量库、Retriever；
- 检索评测（Hit@K / Recall@K）；
- DeepSeek LLM Client、Prompt Builder、TestCase Generator；
- Quality Evaluator（接口/参数/场景/引用检查）；
- Pipeline 编排；
- Streamlit 页面与 JSON 导出；
- 集成测试、README、演示文档。

---

## 9. 面试讲解要点（简短版）

1. **为什么要先定数据模型**：接口、规则、用例、报告都有统一契约，模块之间不会字段打架；Pydantic 在构造时就做校验。
2. **为什么 OpenAPI 不走 RAG**：路径、方法、参数是结构化事实，直接解析最准确；RAG 只用于自然语言业务规则。
3. **切分策略的取舍**：优先「一条规则一个 Chunk」，只有超长规则才按句子 + 重叠拆，兼顾检索精度和上下文完整。
4. **可追溯性**：每条规则都有 `rule_id`、`source_file`、`section`、`source_locator`、`document_hash`，后续能回到原文、也能判断是否需要重建索引。
5. **测试策略**：全部离线，OpenAPI 用固定样例、业务文档用 fixture，不依赖网络和真实 API，适合持续回归。

---

**本文只描述当前真实状态。T05 及之后的功能尚未开发，后续完成任务后应更新本文档。**
