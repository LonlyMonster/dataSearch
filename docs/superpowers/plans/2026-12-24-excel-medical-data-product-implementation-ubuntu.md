# Excel 医疗数据查询与修正产品实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**目标** 在 Ubuntu 服务器上交付可云端部署的医疗数据网页，支持局域网与远程访问，完成 502 列导入、查询、编辑、留痕和模板导出。

**Architecture:** 采用单仓库双应用结构。React + TypeScript + IBM Carbon 提供桌面浏览器界面，Python FastAPI 提供服务器 API，SQLite 3.53.0 保存固定宽表数据和修改历史；导入预检使用临时 SQLite 暂存，正式写入使用单事务，导出使用模板清单和 XlsxWriter 常量内存模式。

**Tech Stack:** Python 3.12、FastAPI、Pydantic、Python 标准库 `sqlite3`（运行时引擎固定为 SQLite 3.53.0）、openpyxl、XlsxWriter、pytest、React 19、TypeScript、Vite、IBM Carbon、TanStack Query、TanStack Table、TanStack Virtual、React Hook Form、Vitest、Testing Library、Playwright。

## 服务器与客户端

目标服务器为 `118.24.53.45`，运行 Ubuntu Server 26.04 LTS 64 位，配置 2 核 CPU、1 GB 内存、40 GB SSD 云硬盘，公网峰值带宽为 200 Mbps。应用地址为 `https://linjiangushiwu.cn`。部署前核实 CPU 架构、可用内存、磁盘余量，分别实测上传和下载的有效吞吐量。

下文 Bash 命令从仓库根目录开始，使用已激活的 Python 3.12 虚拟环境。TEMPLATE_PATH 指向空白模板。

## Global Constraints

- 开发、测试、性能验收和 Ubuntu 发布包统一使用 SQLite 3.53.0。构建时固定应用依赖的 SQLite 动态库并核验实际加载版本，不依赖系统命令行版本。正式库和预检临时库使用同一引擎。

- 仅在远端 Ubuntu 服务器部署。数据库、修改历史、批次和临时文件均在指定服务器。
- Windows 客户端使用 Google Chrome、Firefox 和 Microsoft Edge 稳定版分别验收。Mac 客户端使用 macOS Safari 实机验收。
- 公网和局域网均通过同一 HTTPS 域名直接访问登录页。反向代理后方的应用仅监听服务器回环地址。单管理员使用账号、密码和图形验证码登录。
- 一期不提供备份、恢复、用户回滚、打印、多用户、移动端或触屏适配。
- 一行代表一次住院记录，唯一编号为 `A1.住院号`，内部字段为 `col_013`。
- Excel 文件内住院号为空或重复必须阻止整批导入。
- 已有住院号按字段差异更新；Excel 空白不得覆盖已有非空值；Excel 未出现的旧记录继续保留。
- 只读取 `Sheet1`；要求 502 列、列顺序和原表头一致；仅空格或换行差异为警告。
- 导入正式写入必须在单个 SQLite 事务内完成当前记录、只读原始记录、修改历史和成功批次写入。
- 不保存导入源 Excel；预检临时数据必须在提交、取消、超时或服务退出时删除。
- 导出当前筛选结果；无筛选时导出全部；始终输出全部 502 列并保留模板表头、顺序和样式。
- 导出文件名为 `住院数据_YYYYMMDD_HHmm.xlsx`。
- 设计系统只使用官方 IBM Carbon，不混用其他视觉组件体系。
- 默认列表字段固定为姓名、住院号、手术种类、术前心电图、术后 1 月、3 月和 6 月心电图。
- 详情页使用 18 个分组和一次保存动作；字段级修改历史永久保存；不要求修改原因。
- 浏览器不得把患者字段写入 `localStorage` 或 `IndexedDB`。
- 技术日志不得记录完整姓名、身份证号、手机号、住院记录或 Excel 整行数据。
- 库内最多 100,000 条，单批导入最多 10,000 行，每行 502 列。查询、导入及校验合计、导出三项各自的单次上限为 5,000 毫秒。以设计文档第 16.1 节和 AC-11 至 AC-13 为准。
- 开发采用 TDD。每个任务先写失败测试，再写最小实现，再执行相关测试和全量回归。

---

## 当前实施进度

Task 1 至 Task 3 的代码和资源已落盘。本地后端测试 8 项通过，Ruff 检查通过，并验证了 502 列字段资源的重复生成一致性。当前工作区没有 Git 仓库，提交步骤保留为待完成。

Windows 本地测试进程显式加载 SQLite 3.53.0，实际连接查询已确认版本。使用项目虚拟环境，可从仓库根目录复现：

```powershell
.\.venv\Scripts\python.exe -c "import ctypes,pathlib; dll=ctypes.WinDLL(str(pathlib.Path('.venv/sqlite-3530000/sqlite3.dll').resolve())); import sqlite3,pytest; print(sqlite3.sqlite_version); raise SystemExit(pytest.main(['backend','-v']))"
```

已实现 Task 4 的登录、一次性图形验证码、会话超时、同源校验与技术日志。验证码使用 Pillow 生成 PNG。管理员账号由 `CLINICAL_ADMIN_USERNAME` 和 `CLINICAL_ADMIN_PASSWORD_HASH` 配置，密码哈希可使用 `clinical_data_app.security.encode_password` 生成。

住院记录页已接入 React、Carbon 和 TanStack Table，并连接受保护的查询接口。表格页头和底栏按最新批注实现。

Task 5 至 Task 7 的导入流程已接通，包含模板下载、原始单元格流式解析、预检暂存、问题清单、警告确认、原子提交和查询刷新。SQLite 3.53.0 下的 19 项后端测试、2 项前端测试和前端构建通过。Windows 本地使用 502 列表头、每行 2 个非空字段的 10,000 行合成工作簿测试，预检约 0.58 秒、提交约 0.55 秒。该数据仅用于本地功能验证，性能验收仍需在目标 Ubuntu 环境用高填充率数据并计入网络传输。

应用可通过 `CLINICAL_FRONTEND_DIR` 加载构建产物，使用 `python -m clinical_data_app.main` 启动。HTTPS 仍由反向代理提供。

住院记录页已接通数字和日期区间及枚举多选。详情支持 18 个分组、跨组一次保存、版本冲突校验、独立浏览导入原值和记录级修改历史。全局修改历史支持住院号与来源筛选。

「导出 Excel」按当前生效的筛选与排序导出全部匹配数据，复用原工作簿的表头和版式，新增数据按行写入。无法以 Excel 数值无损呈现的单元格会返回行列位置。下一阶段为 Ubuntu 发布包、四款桌面浏览器实测和三项 5 秒指标验收。

上一轮 SQLite 3.53.0 下的 22 项后端测试、5 项前端测试和生产构建通过。用合成记录验证了版本冲突、保存失败回滚、历史分页及原值保留，并对导出的工作簿执行了重新读取和导入校验。

本地试用反馈已纳入实现。侧边栏入口为「导入 Excel」，导出入口位于住院记录页。SQLite 增加命名常用查询，应用时自动恢复条件并查询。查询区和筛选弹窗收窄，操作按钮统一尺寸及对齐，长历史字段增加行距。预检接口返回最多五条阻止导入的原因，完整清单仍可下载。

## 1. 目标文件结构

```text
data search/
├─ backend/
│  ├─ pyproject.toml
│  ├─ resources/
│  │  ├─ template/项目.xlsx
│  │  ├─ field_definitions.json
│  │  └─ template_manifest.json
│  ├─ src/clinical_data_app/
│  │  ├─ __init__.py
│  │  ├─ main.py
│  │  ├─ config.py
│  │  ├─ database.py
│  │  ├─ security.py
│  │  ├─ logging_config.py
│  │  ├─ fields/
│  │  │  ├─ models.py
│  │  │  ├─ registry.py
│  │  │  └─ build_registry.py
│  │  ├─ schema/
│  │  │  ├─ create_schema.py
│  │  │  └─ migrations.py
│  │  ├─ imports/
│  │  │  ├─ models.py
│  │  │  ├─ template_reader.py
│  │  │  ├─ validator.py
│  │  │  ├─ staging.py
│  │  │  ├─ coordinator.py
│  │  │  └─ error_report.py
│  │  ├─ records/
│  │  │  ├─ models.py
│  │  │  ├─ query_builder.py
│  │  │  ├─ repository.py
│  │  │  └─ service.py
│  │  ├─ exports/
│  │  │  ├─ template_manifest.py
│  │  │  └─ service.py
│  │  └─ api/
│  │     ├─ dependencies.py
│  │     ├─ fields.py
│  │     ├─ imports.py
│  │     ├─ records.py
│  │     └─ exports.py
│  └─ tests/
│     ├─ conftest.py
│     ├─ fields/
│     ├─ schema/
│     ├─ imports/
│     ├─ records/
│     ├─ exports/
│     └─ api/
├─ frontend/
│  ├─ package.json
│  ├─ vite.config.ts
│  ├─ tsconfig.json
│  ├─ index.html
│  ├─ src/
│  │  ├─ main.tsx
│  │  ├─ app/App.tsx
│  │  ├─ app/routes.tsx
│  │  ├─ api/client.ts
│  │  ├─ api/types.ts
│  │  ├─ components/AppShell.tsx
│  │  ├─ components/ConnectionBanner.tsx
│  │  ├─ features/records/
│  │  ├─ features/imports/
│  │  ├─ features/exports/
│  │  ├─ features/history/
│  │  └─ styles/app.scss
│  └─ tests/
├─ packaging/
│  └─ ubuntu/
│     ├─ clinical-data.service
│     ├─ launcher.py
│     ├─ build_app.sh
│     └─ smoke_test.sh
├─ scripts/
│  ├─ build_resources.py
│  └─ verify_release.py
└─ docs/
   ├─ superpowers/specs/2026-12-24-excel-medical-data-product-design-ubuntu.md
   ├─ superpowers/plans/2026-12-24-excel-medical-data-product-implementation-ubuntu.md
   └─ operations/server-usage.md
```

## 2. 核心接口契约

```python
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

class FieldKind(StrEnum):
    TEXT = "text"
    ENUM = "enum"
    INTEGER = "integer"
    DECIMAL = "decimal"
    MONEY = "money"
    PERCENTAGE = "percentage"
    DATE = "date"

@dataclass(frozen=True)
class FieldDefinition:
    field_code: str
    column_index: int
    excel_column: str
    original_header: str
    display_name: str
    group_code: str
    group_name: str
    kind: FieldKind
    required: bool
    sensitive: bool
    searchable: bool
    filterable: bool
    decimal_places: int | None
    excel_number_format: str

@dataclass(frozen=True)
class ImportIssue:
    row_number: int
    field_code: str | None
    excel_column: str | None
    original_header: str | None
    raw_value: Any
    severity: Literal["warning", "error"]
    reason: str
    suggestion: str

@dataclass(frozen=True)
class PreflightSummary:
    preflight_id: str
    filename: str
    total_rows: int
    created: int
    updated: int
    unchanged: int
    warnings: int
    errors: int
    status: Literal["queued", "running", "ready", "blocked", "committing", "committed", "failed"]

@dataclass(frozen=True)
class ExportArtifact:
    path: Path
    download_name: str
    row_count: int

JsonValue = str | int | float | bool | date | None
```

所有 FastAPI 请求和响应模型继承统一基类，Python 内部使用 snake_case，JSON 使用 camelCase：

```python
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
    )
```

前端请求契约：

```ts
export type FilterOperator =
  | 'eq' | 'ne' | 'contains' | 'starts_with' | 'is_empty'
  | 'gt' | 'gte' | 'lt' | 'lte' | 'between' | 'in';

export type FilterCondition = {
  fieldCode: string;
  operator: FilterOperator;
  value: string | number | Array<string | number> | null;
};

export type SearchRequest = {
  keyword: string;
  surgeryDateFrom: string | null;
  surgeryDateTo: string | null;
  filters: FilterCondition[];
  sortField: string;
  sortDirection: 'asc' | 'desc';
  page: number;
  pageSize: 20 | 50 | 100;
};

export type RecordPatch = {
  version: number;
  values: Record<string, string | number | boolean | null>;
};
```

---

### Task 1: 建立后端工程、测试框架和配置边界

**Files:**
- Create: `.gitignore`
- Create: `backend/pyproject.toml`
- Create: `backend/src/clinical_data_app/__init__.py`
- Create: `backend/src/clinical_data_app/config.py`
- Create: `backend/tests/test_config.py`

**Interfaces:**
- Consumes: 无。
- Produces: `AppConfig.from_environment() -> AppConfig`、统一 Python 包结构、pytest 执行入口。

- [x] **Step 1: 写配置失败测试**

```python
from pathlib import Path

from clinical_data_app.config import AppConfig

def test_default_config_binds_loopback_and_separates_data_dir(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CLINICAL_DATA_DIR", str(tmp_path / "data"))
    config = AppConfig.from_environment()
    assert config.host == "127.0.0.1"
    assert config.port == 8765
    assert config.data_dir == tmp_path / "data"
    assert config.database_path == tmp_path / "data" / "clinical-data.sqlite3"
    assert config.preflight_dir == tmp_path / "data" / "preflight"
```

- [x] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/test_config.py -v`

Expected: FAIL，错误包含 `ModuleNotFoundError: No module named 'clinical_data_app'`。

- [x] **Step 3: 创建工程配置**

`backend/pyproject.toml` 使用以下依赖和工具配置：

```toml
[build-system]
requires = ["hatchling>=1.27,<2"]
build-backend = "hatchling.build"

[project]
name = "clinical-data-app"
version = "0.1.0"
requires-python = ">=3.12,<3.14"
dependencies = [
  "fastapi>=0.115,<1",
  "uvicorn>=0.34,<1",
  "pydantic>=2.10,<3",
  "python-multipart>=0.0.20,<1",
  "openpyxl>=3.1,<4",
  "XlsxWriter>=3.2,<4",
]

[project.optional-dependencies]
dev = [
  "httpx>=0.28,<1",
  "pytest>=8.3,<9",
  "pytest-cov>=6,<7",
  "pyinstaller>=6.11,<7",
  "ruff>=0.9,<1",
]

[tool.hatch.build.targets.wheel]
packages = ["src/clinical_data_app"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
addopts = "-q --strict-markers"

[tool.ruff]
target-version = "py312"
line-length = 100
```

`.gitignore` 必须包含：

```gitignore
.venv/
__pycache__/
.pytest_cache/
.ruff_cache/
htmlcov/
.coverage
frontend/node_modules/
frontend/dist/
backend/dist/
packaging/ubuntu/dist/
*.sqlite3
*.sqlite3-shm
*.sqlite3-wal
.superpowers/
.scratch/
```

- [x] **Step 4: 实现最小配置对象**

```python
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class AppConfig:
    host: str
    port: int
    data_dir: Path
    database_path: Path
    preflight_dir: Path

    @classmethod
    def from_environment(cls) -> "AppConfig":
        data_dir = Path(os.environ["CLINICAL_DATA_DIR"]).expanduser().resolve()
        return cls(
            host="127.0.0.1",
            port=int(os.environ.get("CLINICAL_DATA_PORT", "8765")),
            data_dir=data_dir,
            database_path=data_dir / "clinical-data.sqlite3",
            preflight_dir=data_dir / "preflight",
        )
```

- [x] **Step 5: 安装依赖并运行测试和静态检查**

Run: `cd backend && python -m pip install -e ".[dev]"`

Expected: 安装成功，退出码 0。

Run: `cd backend && python -m pytest tests/test_config.py -v`

Expected: PASS，1 test passed。

Run: `cd backend && python -m ruff check src tests`

Expected: `All checks passed!`。

- [ ] **Step 6: 提交**

```bash
git add .gitignore backend/pyproject.toml backend/src/clinical_data_app backend/tests/test_config.py
git commit -m "build: scaffold clinical data backend"
```

---

### Task 2: 生成完整 502 列字段字典和模板清单

**Files:**
- Create: `backend/resources/template/项目.xlsx`
- Create: `backend/src/clinical_data_app/fields/models.py`
- Create: `backend/src/clinical_data_app/fields/build_registry.py`
- Create: `backend/src/clinical_data_app/fields/registry.py`
- Create: `backend/resources/field_definitions.json`
- Create: `backend/resources/template_manifest.json`
- Create: `backend/tests/fields/test_build_registry.py`
- Create: `scripts/build_resources.py`

**Interfaces:**
- Consumes: 原始模板 `$TEMPLATE_PATH`。
- Produces: `build_registry(template_path: Path) -> list[FieldDefinition]`、`load_registry(path: Path) -> FieldRegistry`、完整模板样式清单。

- [x] **Step 1: 把无患者数据模板复制为受控资源**

Run: `mkdir -p backend/resources/template`

Expected: 目录存在。

Run: `cp -- "${TEMPLATE_PATH:?请指定空白模板}" 'backend/resources/template/项目.xlsx'`

Expected: 目标文件存在，工作簿仍只有表头和 `Sheet1`。

- [x] **Step 2: 写字段字典失败测试**

```python
from pathlib import Path

from clinical_data_app.fields.build_registry import build_registry

TEMPLATE = Path(__file__).parents[2] / "resources" / "template" / "项目.xlsx"

def test_registry_is_complete_and_matches_approved_counts():
    fields = build_registry(TEMPLATE)
    assert len(fields) == 502
    assert [field.field_code for field in fields] == [f"col_{i:03d}" for i in range(1, 503)]
    assert sum(field.kind.value in {"integer", "decimal", "money", "percentage"} for field in fields) == 224
    assert sum(field.kind.value == "date" for field in fields) == 14
    assert sum(field.kind.value in {"text", "enum"} for field in fields) == 264
    assert fields[12].field_code == "col_013"
    assert fields[12].original_header == "A1.住院号"
    assert fields[12].required is True
    assert sum(field.required for field in fields) == 1
    assert len({field.group_code for field in fields}) == 18

def test_ambiguous_time_fields_remain_text():
    fields = build_registry(TEMPLATE)
    by_code = {field.field_code: field for field in fields}
    for code in ("col_044", "col_046", "col_253", "col_258", "col_263"):
        assert by_code[code].kind.value == "text"
```

- [x] **Step 3: 运行字段字典测试并确认失败**

Run: `cd backend && python -m pytest tests/fields/test_build_registry.py -v`

Expected: FAIL，错误包含 `No module named 'clinical_data_app.fields'`。

- [x] **Step 4: 实现精确列分类常量**

`build_registry.py` 必须使用以下已批准列集合，不能在运行时按表头猜类型：

```python
from itertools import chain

def inclusive(start: int, end: int) -> set[int]:
    return set(range(start, end + 1))

NUMERIC_COLUMNS = set().union(
    {19, 21, 25, 26, 27, 28},
    inclusive(54, 58), {60, 61}, inclusive(63, 136),
    inclusive(137, 169), {178, 179}, inclusive(181, 216), {223, 224},
    {232, 243, 246, 247, 248, 250, 255},
    {268, 269, 275, 277, 282, 284, 289, 291, 296, 298, 303, 305, 310, 312},
    {325, 338, 349},
    inclusive(394, 398), inclusive(400, 405), {407, 409, 410, 411, 412},
    set(range(450, 489, 2)), {490, 492, 494, 496},
)

DATE_COLUMNS = {1, 15, 16, 17, 18, 50, 51, 53, 254, 259, 260, 264, 265, 499}
AMBIGUOUS_TEXT_COLUMNS = {44, 46, 253, 258, 263}

GROUP_COLUMNS = {
    "patient_basic": {2, *range(6, 13), 15, *range(20, 25), 26, 27, 28},
    "hospitalization": {13, 14, 16, 17, 18, 19, 25},
    "risk_factors": set(range(29, 37)),
    "history_preop": {3, 4, *range(37, 54)},
    "preop_labs": set(range(54, 114)),
    "postop_labs": set(range(114, 137)),
    "preop_echo": set(range(137, 180)),
    "postop_echo": set(range(180, 225)),
    "imaging_vascular": set(range(225, 231)),
    "surgery_basic": {5, *range(231, 267)},
    "cabg": set(range(267, 313)),
    "valve": set(range(313, 354)),
    "other_surgery": set(range(354, 392)),
    "periop_recovery": set(range(392, 419)),
    "preop_medication": set(range(419, 435)),
    "discharge_medication": set(range(435, 449)),
    "ecg_followup": {1, *range(449, 499)},
    "document_management": set(range(499, 503)),
}

assert len(NUMERIC_COLUMNS) == 224
assert len(DATE_COLUMNS) == 14
assert not NUMERIC_COLUMNS & DATE_COLUMNS
assert set(chain.from_iterable(GROUP_COLUMNS.values())) == set(range(1, 503))
assert sum(len(columns) for columns in GROUP_COLUMNS.values()) == 502
```

数字子类型必须由明确规则生成：费用列 `25` 为 `money`；包含 `%`、`百分比`、`塌陷率`、`狭窄程度` 的数值列为 `percentage`；计数、天数、次数和吻合口数列为 `integer`；其余数值列为 `decimal`。编号、手机、身份证号和枚举编码列保持文本或枚举。

一期只把表头中已明确给出允许值映射的 `col_005` 定义为枚举，允许值为字符串 `1` 至 `7` 及表头中的对应中文含义。其余非数值、非日期字段保守定义为文本，不根据字段名称猜测允许值，不拒绝历史文本。后续增加枚举必须先修改字段字典和测试，不能在运行时推断。

- [x] **Step 5: 实现显示名、重复表头和 18 分组名称**

```python
GROUP_NAMES = {
    "patient_basic": "患者基本信息",
    "hospitalization": "住院信息",
    "risk_factors": "危险因素",
    "history_preop": "病史与术前状态",
    "preop_labs": "术前检验",
    "postop_labs": "术后检验",
    "preop_echo": "术前超声",
    "postop_echo": "术后超声",
    "imaging_vascular": "影像与血管评估",
    "surgery_basic": "手术基本信息",
    "cabg": "冠脉搭桥",
    "valve": "瓣膜手术",
    "other_surgery": "其他手术",
    "periop_recovery": "围术期与术后恢复",
    "preop_medication": "术前用药",
    "discharge_medication": "出院用药",
    "ecg_followup": "心电图与长期随访",
    "document_management": "文档管理",
}

def display_name(header: str, group_code: str, duplicate_headers: set[str]) -> str:
    normalized = " ".join(header.replace("\n", " ").split())
    if header in duplicate_headers:
        return f"{GROUP_NAMES[group_code]} / {normalized}"
    return normalized
```

- [x] **Step 6: 生成 JSON 资源和模板样式清单**

`scripts/build_resources.py` 必须读取模板并写出 UTF-8 JSON，清单至少包含工作表名、列宽、首行高度、冻结窗格、自动筛选范围、每个表头的字体、填充、边框、对齐、换行和数字格式。运行：

Run: `python scripts/build_resources.py --template backend/resources/template/项目.xlsx --fields backend/resources/field_definitions.json --manifest backend/resources/template_manifest.json`

Expected: 输出 `502 fields written` 和 `template manifest written`，两个 JSON 文件存在。

- [x] **Step 7: 运行测试并检查资源稳定性**

Run: `cd backend && python -m pytest tests/fields/test_build_registry.py -v`

Expected: PASS。

Run in Bash:

```bash
set -euo pipefail
before=$(sha256sum backend/resources/{field_definitions,template_manifest}.json)
python scripts/build_resources.py --template backend/resources/template/项目.xlsx --fields backend/resources/field_definitions.json --manifest backend/resources/template_manifest.json
printf "%s\n" "$before" | sha256sum -c -
```

Expected: 退出码 0，两个文件重新生成后的 SHA256 不变。

- [ ] **Step 8: 提交**

```bash
git add backend/resources backend/src/clinical_data_app/fields backend/tests/fields scripts/build_resources.py
git commit -m "feat: add approved 502-column field registry"
```

---

### Task 3: 建立 SQLite 3.53.0 宽表、迁移和事务边界

在服务启动、迁移及任何业务库写入前，用应用自身的 Python 运行时检查内存连接。正式库与预检库的连接工厂复用同一检查。版本不符时关闭连接并报告期望值与实际值。测试覆盖精确匹配、较低及较高版本拒绝。

```python
def verify_sqlite_version(connection):
    actual = connection.execute("SELECT sqlite_version()").fetchone()[0]
    if actual != "3.53.0":
        raise RuntimeError(f"需要 SQLite 3.53.0，实际加载 {actual}")
```


**Files:**
- Create: `backend/src/clinical_data_app/database.py`
- Create: `backend/src/clinical_data_app/schema/create_schema.py`
- Create: `backend/src/clinical_data_app/schema/migrations.py`
- Create: `backend/tests/schema/test_schema.py`
- Create: `backend/tests/schema/test_transactions.py`

**Interfaces:**
- Consumes: `FieldRegistry`。
- Produces: `Database.connect() -> sqlite3.Connection`、`create_schema(connection, registry) -> None`、`Database.transaction()`。

- [x] **Step 1: 写宽表和约束失败测试**

```python
import sqlite3

import pytest

from clinical_data_app.schema.create_schema import create_schema

def test_schema_contains_502_business_columns_and_unique_hospital_number(connection, registry):
    create_schema(connection, registry)
    columns = connection.execute("PRAGMA table_info(records)").fetchall()
    names = {row[1] for row in columns}
    assert {f"col_{i:03d}" for i in range(1, 503)} <= names
    connection.execute("INSERT INTO records (col_013, version) VALUES (?, 1)", ("H001",))
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO records (col_013, version) VALUES (?, 1)", ("H001",))
```

- [x] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/schema/test_schema.py -v`

Expected: FAIL，错误包含 `No module named 'clinical_data_app.schema'`。

- [x] **Step 3: 实现连接配置和事务上下文**

```python
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

class Database:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()
```

- [x] **Step 4: 实现动态宽表 DDL 和审计表**

`create_schema` 必须从字段字典生成 502 个已引用列名，并创建：`records`、`record_changes`、`import_batches`、`import_originals`、`schema_migrations`。SQLite 类型映射为：数值字段以 TEXT 保存精确十进制原串，另存逐单元格显示格式，日期、文本、枚举使用 TEXT。`records.col_013` 使用 `TEXT NOT NULL UNIQUE`，并创建姓名、手术种类、手术日期、入院日期和更新时间索引。

```python
SQLITE_TYPES = {
    "integer": "TEXT",
    "decimal": "TEXT",
    "money": "TEXT",
    "percentage": "TEXT",
    "date": "TEXT",
    "text": "TEXT",
    "enum": "TEXT",
}

def quoted(identifier: str) -> str:
    if not identifier.startswith("col_") or len(identifier) != 7:
        raise ValueError(f"unsafe identifier: {identifier}")
    return f'"{identifier}"'
```

- [x] **Step 5: 写并通过事务回滚测试**

```python
def test_transaction_rolls_back_all_tables(database, registry):
    with pytest.raises(RuntimeError):
        with database.transaction() as connection:
            connection.execute("INSERT INTO records (col_013, version) VALUES ('H001', 1)")
            connection.execute(
                "INSERT INTO import_batches (filename, status) VALUES ('sample.xlsx', 'committed')"
            )
            raise RuntimeError("injected failure")
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 0
```

Run: `cd backend && python -m pytest tests/schema -v`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add backend/src/clinical_data_app/database.py backend/src/clinical_data_app/schema backend/tests/schema
git commit -m "feat: add transactional SQLite wide-table schema"
```

---

### Task 4: 建立服务器身份验证、会话和日志

**Files:**
- Create: `backend/src/clinical_data_app/security.py`
- Create: `backend/src/clinical_data_app/logging_config.py`
- Create: `backend/src/clinical_data_app/main.py`
- Create: `backend/src/clinical_data_app/api/dependencies.py`
- Create: `backend/tests/api/test_health_security.py`
- Create: `backend/tests/test_logging.py`

**Interfaces:**
- Consumes: `AppConfig`、`Database`。
- Produces: `create_app(config, auth_provider)`、管理员认证会话、健康检查和会话接口。

- [x] **Step 1: 写安全失败测试**

```python
def test_api_rejects_requests_without_session(client):
    response = client.get("/api/fields")
    assert response.status_code == 401

def test_session_expires(expired_session_client):
    assert expired_session_client.get("/api/fields").status_code == 401


def test_mutation_rejects_foreign_origin(authenticated_client):
    response = authenticated_client.post(
        "/api/imports/preflight",
        headers={"Origin": "https://example.com"},
    )
    assert response.status_code == 403
```

- [x] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/api/test_health_security.py -v`

Expected: FAIL。

- [x] **Step 3: 实现管理员认证和同源写保护**

服务器生成 4 位随机字母数字图形验证码，将挑战绑定至当前登录请求上下文，有效期 60 秒。登录接口一次接收账号、密码和验证码，服务端原子核销挑战并校验输入。每次换图立即作废旧挑战，登录失败后重新发码。测试密码错误、验证码缺失、错误、过期和重复使用时均无法取得业务会话。全部校验通过后设置 Secure、HttpOnly、SameSite 会话 Cookie。所有业务接口和下载校验会话，退出或过期后拒绝访问。通过 /api/session 返回防伪令牌，写操作校验 Origin 和 X-CSRF-Token。禁止缓存医疗响应。缺少认证配置时不允许访问业务数据。

连续 30 分钟无操作自动退出。服务端记录登录或最近一次用户活动时间。前端在用户点击、输入、滚动时限频上报活动，同一会话的标签页共享到期时间。后台轮询和自动刷新不续期。服务端先检查过期再处理活动上报，过期会话返回 401。各标签页到期后隐藏患者信息并返回登录页，后台标签页恢复时先检查会话。

用可控时钟验证空闲 29 分 59 秒仍有效，满 30 分钟失效。覆盖主动操作重新计时、持续轮询仍超时、多标签页同步退出及过期后拒绝旧凭证。

```python
SAFE_ORIGINS = {os.environ["CLINICAL_HTTPS_ORIGIN"]}

def validate_origin(origin: str | None) -> None:
    if origin not in SAFE_ORIGINS:
        raise HTTPException(status_code=403, detail="请求来源不受信任")
```

- [x] **Step 4: 实现去敏技术日志**

日志结构只允许：时间、级别、事件名、诊断编号、模块、异常类型和不包含患者值的摘要。测试必须证明姓名、身份证号、手机号和任意 Excel 行内容不会出现在日志文本中。

- [x] **Step 5: 实现健康检查和应用工厂**

```python
@app.get("/api/health")
def health() -> dict[str, str]:
    with database.connect() as connection:
        connection.execute("SELECT 1").fetchone()
    return {"status": "ok", "storage": "server"}
```

应用不得配置跨域中间件。Uvicorn 启动命令必须从 `AppConfig.host` 读取并断言为 `127.0.0.1`。

- [x] **Step 6: 运行测试**

Run: `cd backend && python -m pytest tests/api/test_health_security.py tests/test_logging.py -v`

Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add backend/src/clinical_data_app/main.py backend/src/clinical_data_app/security.py backend/src/clinical_data_app/logging_config.py backend/src/clinical_data_app/api backend/tests/api backend/tests/test_logging.py
git commit -m "feat: secure loopback API with authenticated session"
```

---

### Task 5: 实现 Excel 模板读取和完整预检解析

**Files:**
- Create: `backend/src/clinical_data_app/imports/models.py`
- Create: `backend/src/clinical_data_app/imports/template_reader.py`
- Create: `backend/src/clinical_data_app/imports/validator.py`
- Create: `backend/tests/imports/test_template_reader.py`
- Create: `backend/tests/imports/test_value_validation.py`
- Create: `backend/tests/fixtures/build_workbooks.py`

**Interfaces:**
- Consumes: `FieldRegistry`、上传的 `.xlsx` 临时路径。
- Produces: `read_and_validate(path, registry) -> ParsedWorkbook`、`normalize_value(field, raw) -> JsonValue`。

- [ ] **Step 1: 写模板校验失败测试**

```python
def test_missing_sheet1_is_hard_error(workbook_factory, registry):
    path = workbook_factory(sheet_name="Other")
    parsed = read_and_validate(path, registry)
    assert parsed.has_errors
    assert parsed.issues[0].reason == "缺少工作表 Sheet1"

def test_header_whitespace_difference_is_warning(workbook_factory, registry):
    path = workbook_factory(header_overrides={69: "  INR\n"})
    parsed = read_and_validate(path, registry)
    assert parsed.error_count == 0
    assert parsed.warning_count == 1
    assert parsed.issues[0].field_code == "col_069"

def test_column_reorder_is_hard_error(workbook_factory, registry):
    path = workbook_factory(swapped_columns=(69, 70))
    parsed = read_and_validate(path, registry)
    assert parsed.error_count >= 2
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/imports/test_template_reader.py -v`

Expected: FAIL。

- [ ] **Step 3: 实现只读工作簿解析**

按行流式读取工作表 XML，按单元格坐标解析原始值、共享字符串、类型、公式缓存、样式及数字格式。不得先转浮点再还原。保留有效小数位和原格式明确指定的末尾零，格式不得隐藏实际精度。无法可靠解释的格式必须定位并阻止导入。字段级 decimal_places 不得用于强制格式化。当前值关联单元格级格式，修改时采用新输入的精确位数。API 用字符串传递数值和显示文本。

使用 `openpyxl.load_workbook(path, read_only=True, data_only=True)`。只读取 `Sheet1`，其他工作表写入一个提示但不读取。首行按原列位置验证 502 个表头；标准化函数只移除空白和换行用于判断警告，不用于改变映射。

```python
def normalized_header(value: object) -> str:
    return "".join(str(value or "").split())

def compare_header(actual: object, expected: str) -> Literal["exact", "warning", "error"]:
    if actual == expected:
        return "exact"
    if normalized_header(actual) == normalized_header(expected):
        return "warning"
    return "error"
```

- [ ] **Step 4: 写数值、日期、文本和枚举失败测试**

```python
@pytest.mark.parametrize(
    ("field_code", "raw", "expected"),
    [
        ("col_021", "67", "67"),
        ("col_027", "68.200", "68.200"),
        ("col_017", datetime(2025, 7, 1), "2025-07-01"),
        ("col_013", 12345, "12345"),
    ],
)
def test_value_normalization(registry, field_code, raw, expected):
    assert normalize_value(registry[field_code], raw) == expected

def test_invalid_numeric_value_is_not_saved_as_text(registry):
    with pytest.raises(ValueValidationError):
        normalize_value(registry["col_027"], "六十八")
```

- [ ] **Step 5: 实现明确类型转换和行级错误定位**

日期内部统一为 ISO `YYYY-MM-DD`，标识字段先按 Excel 原值转换为不使用科学计数法的文本。空单元格转换为专用哨兵 `MISSING`，以区别网页人工清空使用的 `None`。

```python
class MissingValue:
    pass

MISSING = MissingValue()

def normalize_value(field: FieldDefinition, raw: object):
    if raw is None or raw == "":
        return MISSING
    if field.kind is FieldKind.DATE:
        return parse_excel_date(raw).isoformat()
    if field.kind in {FieldKind.INTEGER, FieldKind.DECIMAL, FieldKind.MONEY, FieldKind.PERCENTAGE}:
        # raw 为读取器提取的十进制原串，校验副本，返回原串
        validate_exact_decimal(field, raw)
        return raw
    return str(raw)
```

- [ ] **Step 6: 验证唯一编号和文件内重复**

同一文件内第一次出现的住院号记录其 Excel 行号；第二次出现时为两行都生成硬错误。住院号为空时错误必须指向 `col_013` 和 Excel 列 `M`。

- [ ] **Step 7: 运行导入解析测试**

Run: `cd backend && python -m pytest tests/imports/test_template_reader.py tests/imports/test_value_validation.py -v`

Expected: PASS。

- [ ] **Step 8: 提交**

```bash
git add backend/src/clinical_data_app/imports backend/tests/imports backend/tests/fixtures
git commit -m "feat: validate fixed Excel template and typed rows"
```

---

### Task 6: 实现预检暂存、差异计算和错误清单

**Files:**
- Create: `backend/src/clinical_data_app/imports/staging.py`
- Create: `backend/src/clinical_data_app/imports/error_report.py`
- Create: `backend/tests/imports/test_staging.py`
- Create: `backend/tests/imports/test_diff.py`
- Create: `backend/tests/imports/test_error_report.py`

**Interfaces:**
- Consumes: `ParsedWorkbook`、正式 `Database`。
- Produces: `PreflightStore`、`calculate_diff(staged_row, existing_row, registry) -> RowDiff`、`write_error_report(issues, path) -> Path`。

- [ ] **Step 1: 写空白保护和差异失败测试**

```python
def test_excel_missing_value_does_not_overwrite_existing(registry):
    existing = {"col_013": "H001", "col_027": "68.2"}
    incoming = {"col_013": "H001", "col_027": MISSING}
    diff = calculate_diff(incoming, existing, registry)
    assert diff.changes == {}
    assert diff.merged["col_027"] == "68.2"

def test_non_empty_changed_value_is_audited(registry):
    existing = {"col_013": "H001", "col_027": "68.2"}
    incoming = {"col_013": "H001", "col_027": "69.0"}
    diff = calculate_diff(incoming, existing, registry)
    assert diff.changes == {"col_027": ("68.2", "69.0")}
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/imports/test_diff.py -v`

Expected: FAIL。

- [ ] **Step 3: 实现临时 SQLite 暂存**

每个预检任务创建独立临时数据库 `<preflight_id>.sqlite3`，保存原始单元格、格式、解析值、问题和汇总。仅读取后清理服务器临时上传副本，不改动用户源文件。暂存文件包含创建时间，默认 30 分钟过期；提交、取消、失败和服务退出都调用 `PreflightStore.remove(preflight_id)`。

暂存库固定包含三张表：

- `preflight_meta(key TEXT PRIMARY KEY, value_json TEXT NOT NULL)` 保存文件名、哈希、创建时间和状态。
- `staged_rows(row_number INTEGER PRIMARY KEY, original_cells_json TEXT NOT NULL, hospital_no TEXT NOT NULL, values_json TEXT NOT NULL, provided_fields_json TEXT NOT NULL, action TEXT NOT NULL, changes_json TEXT NOT NULL)` 保存解析行和差异；Excel 空白字段不进入 `provided_fields_json`。
- `issues(id INTEGER PRIMARY KEY, row_number INTEGER NOT NULL, field_code TEXT, excel_column TEXT, original_header TEXT, raw_value TEXT, severity TEXT NOT NULL, reason TEXT NOT NULL, suggestion TEXT NOT NULL)` 保存错误清单内容。

`values_json` 只包含非空导入值，`provided_fields_json` 是相同字段编码的排序数组。这样正式提交时可以区分“Excel 未提供”和“提供了非空新值”，不会把暂存 JSON 的 `null` 误当成人工清空。

```python
class PreflightStore:
    def __init__(self, directory: Path, ttl_seconds: int = 1800):
        self.directory = directory
        self.ttl_seconds = ttl_seconds

    def path_for(self, preflight_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", preflight_id):
            raise ValueError("invalid preflight id")
        return self.directory / f"{preflight_id}.sqlite3"
```

- [ ] **Step 4: 实现新增、更新和无变化统计**

差异计算按 `col_013` 一次查询已有记录。新编号标记为 create；已有编号逐字段合并；没有真实变化标记 unchanged。禁止对 Excel 未出现的数据库记录做任何操作。

- [ ] **Step 5: 实现错误清单工作簿**

错误清单列固定为：Excel 行号、Excel 列、原始表头、网页字段名、字段分组、原始值、错误级别、错误原因、修正建议。使用 XlsxWriter 常量内存模式；患者原始值仅出现在用户主动下载的错误清单，不写入技术日志。

- [ ] **Step 6: 运行测试**

Run: `cd backend && python -m pytest tests/imports/test_staging.py tests/imports/test_diff.py tests/imports/test_error_report.py -v`

Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add backend/src/clinical_data_app/imports/staging.py backend/src/clinical_data_app/imports/error_report.py backend/tests/imports
git commit -m "feat: stage import previews and generate error reports"
```

---

### Task 7: 实现异步预检、原子提交和导入 API

**Files:**
- Create: `backend/src/clinical_data_app/imports/coordinator.py`
- Create: `backend/src/clinical_data_app/api/imports.py`
- Modify: `backend/src/clinical_data_app/main.py`
- Create: `backend/tests/imports/test_atomic_commit.py`
- Create: `backend/tests/api/test_imports_api.py`

**Interfaces:**
- Consumes: 模板读取、验证器、暂存、`Database`。
- Produces: `ImportCoordinator.start_preflight()`、`commit()`、`GET/POST /api/imports/*`。

- [ ] **Step 1: 写原子提交失败测试**

```python
def test_commit_rolls_back_records_changes_and_batch_on_failure(
    coordinator, database, ready_preflight, monkeypatch
):
    monkeypatch.setattr(coordinator, "_write_batch", lambda connection, summary: (_ for _ in ()).throw(RuntimeError("injected")))
    with pytest.raises(RuntimeError):
        coordinator.commit(ready_preflight.preflight_id)
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM record_changes").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 0
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/imports/test_atomic_commit.py -v`

Expected: FAIL。

- [ ] **Step 3: 实现后台任务状态机**

使用单进程 `ThreadPoolExecutor(max_workers=1)` 串行执行 Excel 预检和提交，避免 SQLite 并发写入。状态只允许：queued -> running -> ready 或 blocked；ready -> committing -> committed 或 failed。blocked 不允许提交；有 warning 的 ready 任务要求请求体 `warnings_confirmed=true`。

- [ ] **Step 4: 实现单事务提交**

```python
def commit(self, preflight_id: str, warnings_confirmed: bool) -> PreflightSummary:
    staged = self.store.load(preflight_id)
    if staged.summary.errors:
        raise ImportBlocked("预检存在硬错误")
    if staged.summary.warnings and not warnings_confirmed:
        raise WarningConfirmationRequired("必须确认警告")
    with self.database.transaction() as connection:
        batch_id = self._write_batch(connection, staged.summary)
        for row in staged.rows:
            record_id = self._merge_record(connection, row, batch_id)
            self._append_original(connection, batch_id, record_id, row)
    self.store.remove(preflight_id)
    return replace(staged.summary, status="committed")
```

`import_originals` 用批次 ID 和行号作为联合主键，另存稳定记录 ID 和 original_cells_json。每一行都必须追加，包括无变化行。使用 SQLite 触发器禁止 UPDATE、DELETE，并禁止替换写入。详情提供只读按批次查询。测试清空、再次导入、手动修改后原值及格式不变，失败事务不留下部分原始记录。

`_merge_record` 将小数位变化计入差异，必须只为真实变化写 `record_changes`，新记录的非空字段以旧值 `None` 写入历史；无变化记录不写历史。

- [ ] **Step 5: 实现导入 API**

端点：

- `POST /api/imports/preflight`：接收一个 `.xlsx`，保存到临时文件并立即排队，返回 202 和 `preflight_id`。
- `GET /api/imports/{preflight_id}`：返回状态和数量。
- `GET /api/imports/{preflight_id}/errors.xlsx`：仅 blocked 或有 warning 时返回错误清单。
- `POST /api/imports/{preflight_id}/commit`：提交 ready 预检。
- `DELETE /api/imports/{preflight_id}`：取消并删除暂存。

- [ ] **Step 6: 写并通过 API 测试**

```python
def test_blocked_preflight_cannot_commit(authenticated_client, invalid_workbook):
    response = authenticated_client.post(
        "/api/imports/preflight",
        files={"file": ("invalid.xlsx", invalid_workbook, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=csrf_headers(authenticated_client),
    )
    preflight_id = response.json()["preflightId"]
    wait_for_status(authenticated_client, preflight_id, "blocked")
    commit = authenticated_client.post(
        f"/api/imports/{preflight_id}/commit",
        json={"warningsConfirmed": False},
        headers=csrf_headers(authenticated_client),
    )
    assert commit.status_code == 409
```

Run: `cd backend && python -m pytest tests/imports/test_atomic_commit.py tests/api/test_imports_api.py -v`

Expected: PASS。

- [ ] **Step 7: 提交**

```bash
git add backend/src/clinical_data_app/imports/coordinator.py backend/src/clinical_data_app/api/imports.py backend/src/clinical_data_app/main.py backend/tests/imports/test_atomic_commit.py backend/tests/api/test_imports_api.py
git commit -m "feat: add atomic import workflow API"
```

---

### Task 8: 实现安全查询、组合筛选、排序和分页 API

**Files:**
- Create: `backend/src/clinical_data_app/records/models.py`
- Create: `backend/src/clinical_data_app/records/query_builder.py`
- Create: `backend/src/clinical_data_app/records/repository.py`
- Create: `backend/src/clinical_data_app/api/records.py`
- Create: `backend/tests/records/test_query_builder.py`
- Create: `backend/tests/api/test_record_search.py`

**Interfaces:**
- Consumes: `FieldRegistry`、`Database`。
- Produces: `build_search_query(request, registry) -> SqlQuery`、`POST /api/records/search`。

- [ ] **Step 1: 写查询构建失败测试**

```python
def test_filters_are_parameterized_and_joined_with_and(registry):
    request = SearchRequest(
        keyword="李",
        surgery_date_from="2025-01-01",
        surgery_date_to="2025-12-31",
        filters=[
            FilterCondition(field_code="col_021", operator="gte", value=60),
            FilterCondition(field_code="col_005", operator="in", value=["2", "5"]),
        ],
        sort_field="col_016",
        sort_direction="desc",
        page=1,
        page_size=20,
    )
    query = build_search_query(request, registry)
    assert "col_021" in query.sql
    assert "?" in query.sql
    assert "李" not in query.sql
    assert " ORDER BY \"col_016\" DESC, id DESC" in query.sql
    assert query.params[-2:] == (20, 0)

def test_unknown_field_code_is_rejected(registry):
    request = minimal_search(filters=[FilterCondition(field_code="drop_table", operator="eq", value="x")])
    with pytest.raises(InvalidFilterField):
        build_search_query(request, registry)
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/records/test_query_builder.py -v`

Expected: FAIL。

- [ ] **Step 3: 实现字段和运算符白名单**

全局检索字段固定为 `col_013`、`col_002`、`col_005`、`col_267`、`col_313`、`col_354`、`col_390`、`col_391` 和日期 `col_017`。默认列表字段固定为 `col_002`、`col_013`、`col_005`、`col_449`、`col_453`、`col_457`、`col_461`。默认排序为 `col_016 DESC, id DESC`。

数值筛选与排序使用基于 Decimal 的 SQLite 自定义比较规则，禁止按字符串字典序或浮点比较。每个运算符根据字段类型验证：文本允许 contains、eq、starts_with、is_empty；枚举允许 eq、in、is_empty；数值允许 eq、ne、gt、gte、lt、lte、between、is_empty；日期允许 eq、before 对应 lt、after 对应 gt、between、is_empty。所有值使用 SQLite 参数，不拼接用户值。

- [ ] **Step 4: 实现分页和脱敏结果**

列表响应只包含内部 id、version 和 7 个默认字段。字段字典标记为 sensitive 的列表值通过 `mask_sensitive(field_code, value)` 处理，详情接口不使用该函数。

- [ ] **Step 5: 实现搜索 API**

`POST /api/records/search` 请求体使用 `SearchRequest`。返回 `items`、`total`、`page`、`pageSize`、`sortField` 和 `sortDirection`。页码从 1 开始，只允许 20、50、100。

- [ ] **Step 6: 运行查询和 API 测试**

Run: `cd backend && python -m pytest tests/records/test_query_builder.py tests/api/test_record_search.py -v`

Expected: PASS，并验证关键字包含匹配、住院号前缀、AND 条件、枚举内部 OR、手术日期闭区间和稳定排序。

- [ ] **Step 7: 提交**

```bash
git add backend/src/clinical_data_app/records backend/src/clinical_data_app/api/records.py backend/tests/records backend/tests/api/test_record_search.py
git commit -m "feat: add secure record search and filtering"
```

---

### Task 9: 实现详情分组、人工编辑、版本冲突和历史 API

**Files:**
- Create: `backend/src/clinical_data_app/records/service.py`
- Modify: `backend/src/clinical_data_app/api/records.py`
- Create: `backend/src/clinical_data_app/api/fields.py`
- Create: `backend/src/clinical_data_app/api/history.py`
- Create: `backend/tests/records/test_record_update.py`
- Create: `backend/tests/api/test_record_detail.py`
- Create: `backend/tests/api/test_history_api.py`

**Interfaces:**
- Consumes: `FieldRegistry`、`Database`、查询 repository。
- Produces: `RecordService.get_detail()`、`update_record()`、字段定义和修改历史端点。

- [ ] **Step 1: 写人工清空和版本冲突失败测试**

```python
def test_manual_null_explicitly_clears_optional_field_and_audits(service, seeded_record):
    updated = service.update_record(
        record_id=seeded_record.id,
        expected_version=1,
        values={"col_027": None},
    )
    assert updated.version == 2
    history = service.get_history(seeded_record.id)
    assert history[0].field_code == "col_027"
    assert history[0].old_value == "68.2"
    assert history[0].new_value is None
    assert history[0].source == "manual"

def test_stale_version_is_rejected(service, seeded_record):
    service.update_record(seeded_record.id, 1, {"col_027": "69.0"})
    with pytest.raises(RecordVersionConflict):
        service.update_record(seeded_record.id, 1, {"col_027": "70.0"})
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/records/test_record_update.py -v`

Expected: FAIL。

- [ ] **Step 3: 实现详情和 18 分组返回**

`GET /api/records/{id}` 返回 id、version、完整住院号和 18 个分组摘要。`GET /api/records/{id}/groups/{group_code}` 只返回该组字段值和字段定义。`GET /api/fields` 返回全部字段定义。分组代码必须来自 Task 2 的 `GROUP_COLUMNS`，不允许前端自行划分。

- [ ] **Step 4: 实现一次保存动作**

`PATCH /api/records/{id}` 请求体含 `version` 和 changed values。后端从数据库读取完整记录，将 changes 合并后校验全部 502 字段；`None` 表示人工清空，缺少的 key 表示未修改。住院号改动必须重新验证唯一约束。

```python
with self.database.transaction() as connection:
    current = self.repository.get_for_update(connection, record_id)
    if current.version != expected_version:
        raise RecordVersionConflict(record_id)
    merged = {**current.values, **values}
    self.validator.validate_complete_record(merged)
    changes = changed_values(current.values, merged)
    self.repository.update(connection, record_id, current.version + 1, changes)
    self.repository.append_history(connection, record_id, changes, source="manual")
```

- [ ] **Step 5: 实现历史查询**

`GET /api/records/{id}/history?limit=100&cursor=<id>` 按修改时间和内部历史 id 倒序返回字段编码、显示名快照、旧值、新值、来源、批次号和时间。`GET /api/history?hospitalNo=<value>&source=<manual|import>&limit=100&cursor=<id>` 提供全局历史列表，住院号和来源均为可选筛选参数。两个端点都只读，不提供删除或恢复端点。

- [ ] **Step 6: 运行测试**

Run: `cd backend && python -m pytest tests/records/test_record_update.py tests/api/test_record_detail.py tests/api/test_history_api.py -v`

Expected: PASS，覆盖唯一住院号、整条校验、人工清空、无变化保存、版本冲突和事务回滚。

- [ ] **Step 7: 提交**

```bash
git add backend/src/clinical_data_app/records/service.py backend/src/clinical_data_app/api/records.py backend/src/clinical_data_app/api/fields.py backend/src/clinical_data_app/api/history.py backend/tests/records/test_record_update.py backend/tests/api/test_record_detail.py backend/tests/api/test_history_api.py
git commit -m "feat: add grouped record editing and audit history"
```

---

### Task 10: 实现原模板 502 列导出

**Files:**
- Create: `backend/src/clinical_data_app/exports/template_manifest.py`
- Create: `backend/src/clinical_data_app/exports/service.py`
- Create: `backend/src/clinical_data_app/api/exports.py`
- Create: `backend/tests/exports/test_export_service.py`
- Create: `backend/tests/api/test_export_api.py`

**Interfaces:**
- Consumes: `SearchRequest`、查询构建器、字段字典、模板样式清单。
- Produces: `ExportService.export(search_request, output_dir) -> ExportArtifact`、`POST /api/exports`。

- [ ] **Step 1: 写导出往返失败测试**

```python
def test_export_preserves_502_headers_order_and_types(export_service, seeded_records, registry):
    artifact = export_service.export(minimal_search(), output_dir=tmp_path)
    workbook = load_workbook(artifact.path, read_only=False, data_only=False)
    sheet = workbook["Sheet1"]
    assert sheet.max_column == 502
    assert [sheet.cell(1, i).value for i in range(1, 503)] == [field.original_header for field in registry]
    assert sheet["M2"].data_type == "s"
    assert sheet["Q2"].is_date
    assert sheet["AA2"].data_type == "n"
    assert artifact.download_name.startswith("住院数据_")
    assert artifact.download_name.endswith(".xlsx")
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/exports/test_export_service.py -v`

Expected: FAIL。

- [ ] **Step 3: 实现常量内存导出**

根据 `template_manifest.json` 核对源模板字节。直接保留原工作簿中的表头、样式及其余资源，在 `Sheet1` 中按当前查询的稳定顺序流式写入数据行。导出忽略列表分页，按文件实际行数更新工作表范围。错误清单继续使用 XlsxWriter。

- [ ] **Step 4: 实现类型化单元格写入**

```python
from datetime import date, datetime, time

def write_value(worksheet, row: int, column: int, field: FieldDefinition, value, formats):
    if value is None:
        worksheet.write_blank(row, column, None, formats[field.field_code])
    elif field.kind is FieldKind.DATE:
        excel_date = datetime.combine(date.fromisoformat(value), time.min)
        worksheet.write_datetime(row, column, excel_date, formats[field.field_code])
    elif field.kind in {FieldKind.INTEGER, FieldKind.DECIMAL, FieldKind.MONEY, FieldKind.PERCENTAGE}:
        write_exact_number(worksheet, row, column, value, formats.for_cell(row, column))
    else:
        worksheet.write_string(row, column, str(value), formats[field.field_code])
```

标识字段格式必须为 `@`。日期格式从字段字典读取。write_exact_number 逐单元格保留原始精度及显示位数，写后核对 XML 数值和格式，无法无损写入则报错并停止下载。

- [ ] **Step 5: 实现导出 API 和临时文件清理**

`POST /api/exports` 接收与列表相同的 `SearchRequest`。响应为附件下载，文件名使用服务器配置的业务时区。响应完成或客户端断开后删除临时导出文件。导出失败不留下可下载的部分文件。

- [ ] **Step 6: 运行导出测试**

Run: `cd backend && python -m pytest tests/exports/test_export_service.py tests/api/test_export_api.py -v`

Expected: PASS，覆盖筛选范围、无筛选全部导出、排序一致、502 列、重复表头、样式和数据类型。

- [ ] **Step 7: 提交**

```bash
git add backend/src/clinical_data_app/exports backend/src/clinical_data_app/api/exports.py backend/tests/exports backend/tests/api/test_export_api.py
git commit -m "feat: export filtered records with template fidelity"
```

---

### Task 11: 建立 React、Carbon、路由和服务器 API 客户端

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/tsconfig.json`
- Create: `frontend/index.html`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/app/App.tsx`
- Create: `frontend/src/app/routes.tsx`
- Create: `frontend/src/api/client.ts`
- Create: `frontend/src/api/types.ts`
- Create: `frontend/src/components/AppShell.tsx`
- Create: `frontend/src/components/ConnectionBanner.tsx`
- Create: `frontend/src/styles/app.scss`
- Create: `frontend/tests/AppShell.test.tsx`

**Interfaces:**
- Consumes: FastAPI `/api/session` 和路由契约。
- Produces: `apiClient`、React 路由外壳、Carbon 单主题和连接状态。

- [ ] **Step 1: 写应用外壳失败测试**

```tsx
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AppShell } from '../src/components/AppShell';

test('renders the four approved navigation entries', () => {
  render(<MemoryRouter><AppShell><div>内容</div></AppShell></MemoryRouter>);
  expect(screen.getByText('住院记录')).toBeInTheDocument();
  expect(screen.getByText('导入 Excel')).toBeInTheDocument();
  expect(screen.getByText('修改历史')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '使用说明' })).toBeInTheDocument();
  expect(screen.queryByText('字段定义')).not.toBeInTheDocument();
});
```

- [ ] **Step 2: 创建前端依赖配置**

`frontend/package.json`：

```json
{
  "name": "clinical-data-frontend",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "test": "vitest run",
    "test:watch": "vitest",
    "e2e": "playwright test"
  },
  "dependencies": {
    "@carbon/icons-react": "^11.0.0",
    "@carbon/react": "^1.0.0",
    "@carbon/styles": "^1.0.0",
    "@tanstack/react-query": "^5.0.0",
    "@tanstack/react-table": "^8.0.0",
    "@tanstack/react-virtual": "^3.0.0",
    "react": "^19.0.0",
    "react-dom": "^19.0.0",
    "react-hook-form": "^7.0.0",
    "react-router-dom": "^7.0.0"
  },
  "devDependencies": {
    "@playwright/test": "^1.0.0",
    "@testing-library/jest-dom": "^6.0.0",
    "@testing-library/react": "^16.0.0",
    "@types/react": "^19.0.0",
    "@types/react-dom": "^19.0.0",
    "@vitejs/plugin-react": "^4.0.0",
    "jsdom": "^26.0.0",
    "sass": "^1.0.0",
    "typescript": "^5.0.0",
    "vite": "^6.0.0",
    "vitest": "^3.0.0"
  }
}
```

- [ ] **Step 3: 运行测试并确认失败**

Run: `cd frontend && npm install`

Expected: 依赖安装成功。

Run: `cd frontend && npm test -- AppShell.test.tsx`

Expected: FAIL，缺少 `AppShell`。

- [ ] **Step 4: 实现 Carbon 单主题应用外壳**

Carbon 登录页同屏显示账号、密码、图形验证码输入框及验证码图片，点击登录一次提交。测试每 60 秒自动刷新、点击图片手动刷新和验证失败后立即刷新，换图时清空验证码输入并验证旧码失效。验证成功进入住院记录。导航只展示住院记录、导入 Excel、修改历史。页头显示产品名称及服务器存储状态。单位、格式和错误直接显示在操作位置，右上角提供“使用说明”按钮，打开 Carbon 弹窗，覆盖导入、纠错、查询、编辑、历史、导出和断线处理。验证三个页面均能打开，关闭按钮和 Esc 可返回并恢复焦点，保留筛选和未保存编辑。另附部署文档。

- [ ] **Step 5: 实现会话和 CSRF API 客户端**

```ts
let csrfToken: string | null = null;

export async function initializeSession(): Promise<void> {
  const response = await fetch('/api/session', { credentials: 'same-origin' });
  if (!response.ok) throw new Error('服务器会话不可用');
  const payload = await response.json() as { csrfToken: string };
  csrfToken = payload.csrfToken;
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const method = (init.method ?? 'GET').toUpperCase();
  const headers = new Headers(init.headers);
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    if (!csrfToken) throw new Error('服务器会话尚未初始化');
    headers.set('X-CSRF-Token', csrfToken);
  }
  return fetch(path, { ...init, headers, credentials: 'same-origin' });
}
```

不得将 CSRF token 或患者数据写入浏览器持久存储。

- [ ] **Step 6: 实现连接横幅**

健康检查失败时显示持续可见的 Carbon inline notification，禁用导入、保存和导出。恢复后重新初始化会话，不自动重放写请求。

- [ ] **Step 7: 运行测试和构建**

Run: `cd frontend && npm test`

Expected: PASS。

Run: `cd frontend && npm run build`

Expected: 生成 `frontend/dist`，退出码 0。

- [ ] **Step 8: 提交**

```bash
git add frontend
git commit -m "feat: scaffold Carbon web application"
```

---

### Task 12: 实现住院记录列表、全局检索和组合筛选界面

**Files:**
- Create: `frontend/src/features/records/searchTypes.ts`
- Create: `frontend/src/features/records/useRecordSearch.ts`
- Create: `frontend/src/features/records/RecordSearchPage.tsx`
- Create: `frontend/src/features/records/FilterBuilder.tsx`
- Create: `frontend/src/features/records/RecordTable.tsx`
- Create: `frontend/tests/RecordSearchPage.test.tsx`

**Interfaces:**
- Consumes: `POST /api/records/search`、字段定义 API。
- Produces: 列表页、URL 内临时查询状态、`SearchRequest`。

- [ ] **Step 1: 写默认列和 AND 筛选失败测试**

```tsx
test('shows the seven approved columns and submits combined filters', async () => {
  renderSearchPage();
  for (const name of ['姓名', '住院号', '手术种类', '术前心电图', '术后随访心电图（1个月）', '术后随访心电图（3个月）', '术后随访心电图（6个月）']) {
    expect(screen.getByRole('columnheader', { name })).toBeInTheDocument();
  }
  await user.type(screen.getByLabelText('全局关键字'), '李');
  await user.click(screen.getByRole('button', { name: '添加筛选条件' }));
  await chooseFilter('年龄', '大于等于', '60');
  await user.click(screen.getByRole('button', { name: '查询' }));
  expect(lastSearchRequest()).toMatchObject({
    keyword: '李',
    filters: [{ fieldCode: 'col_021', operator: 'gte', value: 60 }],
    sortField: 'col_016',
    sortDirection: 'desc'
  });
});
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd frontend && npm test -- RecordSearchPage.test.tsx`

Expected: FAIL。

- [ ] **Step 3: 实现查询表单和日期范围**

顶部工具栏包含全局关键字、手术日期开始、手术日期结束、组合筛选和查询按钮。条件之间固定显示“并且”。枚举多选组件内部生成 `in` 条件。清除全部恢复默认排序、第一页和空筛选。

- [ ] **Step 4: 实现 Carbon 数据表格和服务端分页**

表格只渲染 7 列，固定表头，默认每页 20 条。使用 TanStack Table 管理列和行，Carbon 提供表头、按钮、分页和状态样式。编号使用等宽数字；长文本截断但具备可访问的完整值；点击行进入 `/records/:id`。

表格底栏左侧显示结果总数，右侧显示分页，同一行对齐。页头右侧按顺序使用蓝色 Carbon 主按钮「导入 Excel」和深灰色 Carbon 次按钮「导出 Excel」。测试验证结果数及分页的位置、按钮顺序、名称和样式，并验证导出请求使用当前查询条件。

- [ ] **Step 5: 实现加载、空数据和无结果状态**

加载时使用与 7 列表格匹配的骨架行；数据库无记录时显示“尚无住院记录”和导入入口；筛选无结果时保留条件并提供“清除全部”。API 错误使用 Carbon inline notification，不清空用户输入。

- [ ] **Step 6: 运行测试**

Run: `cd frontend && npm test -- RecordSearchPage.test.tsx`

Expected: PASS，覆盖日期闭区间、分页、默认排序、清除条件和错误状态。

- [ ] **Step 7: 提交**

```bash
git add frontend/src/features/records frontend/tests/RecordSearchPage.test.tsx
git commit -m "feat: add record search and filter workspace"
```

---

### Task 13: 实现 18 分组详情编辑和修改历史界面

**Files:**
- Create: `frontend/src/features/records/RecordDetailPage.tsx`
- Create: `frontend/src/features/records/GroupNavigation.tsx`
- Create: `frontend/src/features/records/FieldEditor.tsx`
- Create: `frontend/src/features/history/RecordHistory.tsx`
- Create: `frontend/src/features/history/HistoryPage.tsx`
- Create: `frontend/src/features/records/useUnsavedChanges.ts`
- Create: `frontend/tests/RecordDetailPage.test.tsx`
- Create: `frontend/tests/ReferencePages.test.tsx`

**Interfaces:**
- Consumes: 详情、分组、PATCH 保存和历史 API。
- Produces: 完整详情页、一次保存动作、版本冲突反馈和未保存离开保护。

- [ ] **Step 1: 写分组和人工清空失败测试**

```tsx
test('renders eighteen groups and submits explicit null for a cleared field', async () => {
  renderRecordDetail();
  expect(screen.getAllByRole('button', { name: /.+/ })).toEqual(expect.arrayContaining([
    expect.objectContaining({ textContent: '患者基本信息' }),
    expect.objectContaining({ textContent: '心电图与长期随访' }),
    expect.objectContaining({ textContent: '文档管理' })
  ]));
  const weight = await screen.findByLabelText('体重');
  await user.clear(weight);
  await user.click(screen.getByRole('button', { name: '保存记录' }));
  expect(lastPatchRequest()).toEqual({ version: 1, values: { col_027: null } });
});
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd frontend && npm test -- RecordDetailPage.test.tsx`

Expected: FAIL。

- [ ] **Step 3: 实现类型化字段编辑器**

`FieldEditor` 根据字段定义渲染 Carbon TextInput、DatePicker、Dropdown 或 MultiSelect。标签始终在控件上方；单位和格式说明显示为 helper text；错误显示在字段下方。数值采用文本输入及十进制校验，保留用户输入的末尾零，不调用 Number、parseFloat 或 toFixed。原始值按批次只读查看。编号和电话使用文本输入，不使用 number input。

- [ ] **Step 4: 实现分组按需加载和一次保存**

左侧显示固定 18 组。进入分组时请求该组值，已修改值保存在 React Hook Form 内存状态。保存时只提交 changed values 和初始 version；后端完成整条记录校验。保存成功后清空 dirty 状态并更新 version。

- [ ] **Step 5: 实现错误定位和版本冲突**

后端字段错误映射到对应 group_code，在左侧分组显示错误标记并自动聚焦第一个错误字段。409 版本冲突显示“记录已在其他标签页更新”，提供“重新加载记录”，不得自动覆盖或自动重放修改。

- [ ] **Step 6: 实现未保存离开保护和历史侧栏**

路由离开和浏览器刷新在 dirty 时要求确认。草稿只在 React 内存中存在。右侧历史按游标加载最近 100 条，显示字段名、旧值、新值、来源、批次号和时间，不提供恢复按钮。

- [ ] **Step 7: 实现全局修改历史页**

`HistoryPage` 使用只读 Carbon 表格显示住院号、字段显示名、旧值、新值、来源、批次和时间，可按住院号及来源筛选，不提供编辑、恢复或删除操作。重复表头必须可通过分组上下文区分。

- [ ] **Step 8: 运行测试**

Run: `cd frontend && npm test -- RecordDetailPage.test.tsx ReferencePages.test.tsx`

Expected: PASS，覆盖 18 分组、字段类型、人工清空、保存、错误定位、版本冲突、离开确认、记录内历史、全局历史和字段提示。

- [ ] **Step 9: 提交**

```bash
git add frontend/src/features/records frontend/src/features/history frontend/tests/RecordDetailPage.test.tsx frontend/tests/ReferencePages.test.tsx
git commit -m "feat: add grouped record editor and history"
```

---

### Task 14: 实现导入预检、错误下载和导出界面

**Files:**
- Create: `frontend/src/features/imports/ImportExportPage.tsx`
- Create: `frontend/src/features/imports/PreflightSummary.tsx`
- Create: `frontend/src/features/imports/useImportJob.ts`
- Create: `frontend/src/features/exports/useExport.ts`
- Create: `frontend/tests/ImportExportPage.test.tsx`

**Interfaces:**
- Consumes: 导入任务和导出 API。
- Produces: 文件选择、进度、预览、警告确认、错误下载、提交和导出交互。

- [ ] **Step 1: 写硬错误阻止提交失败测试**

```tsx
test('blocked preflight exposes error download and disables commit', async () => {
  mockPreflightStatus({
    status: 'blocked', totalRows: 1286, created: 184, updated: 1037,
    unchanged: 60, warnings: 0, errors: 5
  });
  renderImportExportPage();
  await uploadWorkbook('invalid.xlsx');
  expect(await screen.findByText('硬错误 5')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '确认导入' })).toBeDisabled();
  expect(screen.getByRole('button', { name: '下载错误清单' })).toBeEnabled();
});
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd frontend && npm test -- ImportExportPage.test.tsx`

Expected: FAIL。

- [ ] **Step 3: 实现文件选择和任务轮询**

只允许选择一个 `.xlsx`。上传时立即开始计时，上传成功后及时获取阶段状态，完成时立即刷新结果，状态同步等待计入总耗时，显示“读取 Sheet1”“校验模板”“校验数据”“计算差异”或“提交事务”。组件卸载时停止轮询，但不把任务或文件内容写入浏览器持久存储。

- [ ] **Step 4: 实现差异预览和警告确认**

固定展示总行数、新增、更新、无变化、警告和硬错误。blocked 状态禁用提交并启用错误清单下载。只有 warning 的 ready 状态要求勾选“我已确认警告内容”后才能提交。提交中禁用重复操作。

- [ ] **Step 5: 实现导出当前结果和全部记录**

从记录列表进入导出时发送当前 `SearchRequest`；默认查询状态表示全部记录。浏览器使用响应 `Content-Disposition` 文件名下载，不在前端重命名。导出失败显示 inline notification，不改变列表或筛选条件。

- [ ] **Step 6: 运行测试**

Run: `cd frontend && npm test -- ImportExportPage.test.tsx`

Expected: PASS，覆盖成功、警告、硬错误、取消、重复点击、连接中断和导出失败。

- [ ] **Step 7: 提交**

```bash
git add frontend/src/features/imports frontend/src/features/exports frontend/tests/ImportExportPage.test.tsx
git commit -m "feat: add import preview and template export UI"
```

---

### Task 15: 集成前端与 Ubuntu 服务器部署

**Files:**
- Modify: `backend/src/clinical_data_app/main.py`
- Create: `packaging/ubuntu/launcher.py`
- Create: `packaging/ubuntu/clinical-data.service`
- Create: `packaging/ubuntu/build_app.sh`
- Create: `packaging/ubuntu/smoke_test.sh`
- Create: `backend/tests/api/test_static_app.py`

**Interfaces:**
- Consumes: `frontend/dist`、FastAPI app、`AppConfig`。
- Produces: Ubuntu 服务程序、HTTPS 代理配置和部署说明。每个部署使用一份服务器数据库。

- [ ] **Step 1: 写静态应用和回环绑定失败测试**

```python
def test_root_serves_built_frontend(authenticated_client):
    response = authenticated_client.get("/")
    assert response.status_code == 200
    assert "临床数据工作台" in response.text

def test_server_refuses_non_loopback_host(monkeypatch):
    monkeypatch.setenv("CLINICAL_DATA_HOST", "0.0.0.0")
    with pytest.raises(ValueError, match="127.0.0.1"):
        AppConfig.from_environment()
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `cd backend && python -m pytest tests/api/test_static_app.py -v`

Expected: FAIL。

- [ ] **Step 3: 集成前端静态资源和 SPA fallback**

FastAPI 在 API 路由之后挂载打包后的 `frontend/dist/assets`，非 `/api` 路径返回 `index.html`。路径解析基于应用资源目录，不依赖当前工作目录。

- [ ] **Step 4: 实现服务器启动与停止**

在 Ubuntu 上用 systemd 和独立服务账户运行应用。仅允许该账户访问数据目录 `/var/lib/clinical-data`。验证认证配置和数据卷，监听 127.0.0.1:8765，停止前等待事务结束。

- [ ] **Step 5: 构建 Ubuntu 服务发布包**

在 Ubuntu 上构建前端、测试后端、用 PyInstaller onedir 打包。提供 systemd 服务单元。部署时核对 `linjiangushiwu.cn` 的 DNS 解析与目标服务器 `118.24.53.45` 的对应关系，配置匹配该域名的 TLS 证书、续期检查和身份验证。页面与 /api 使用同一 HTTPS 域名，设置 `CLINICAL_HTTPS_ORIGIN=https://linjiangushiwu.cn`。更新不得覆盖数据。

- [ ] **Step 6: 验证云端、局域网及公网**

在 Ubuntu 上执行 smoke_test.sh。从未连接 VPN 的外部网络打开登录页并加载图形验证码。验证内部端口不对外开放，分别在局域网和公网验证同一域名的 DNS 解析、证书链、主机名及有效期，使用该域名完成账号、密码和图形验证码登录并核对同一份记录，未认证 API 返回 401，非法来源写入返回 403。重启服务后核验数据持久化。

- [ ] **Step 7: 运行构建前回归**

Run: `cd frontend && npm run build`

Expected: PASS。

Run: `cd backend && python -m pytest -v`

Expected: PASS。

Run on Ubuntu: `bash packaging/ubuntu/build_app.sh`

Expected: 生成 Ubuntu 可独立安装的服务包。

- [ ] **Step 8: 提交**

```bash
git add backend/src/clinical_data_app/main.py backend/tests/api/test_static_app.py packaging/ubuntu
git commit -m "build: package Ubuntu service"
```

---

### Task 16: 完成跨层验收、性能验收和使用文档

**Files:**
- Create: `frontend/playwright.config.ts`
- Create: `frontend/tests/e2e/clinical-workflow.spec.ts`
- Create: `backend/tests/performance/test_import_baseline.py`
- Create: `backend/tests/performance/test_search_baseline.py`
- Create: `backend/tests/performance/test_export.py`
- Create: `frontend/tests/e2e/performance.spec.ts`
- Create: `scripts/verify_release.py`
- Create: `docs/operations/server-usage.md`

**Interfaces:**
- Consumes: 完整应用、标准模板和生成的成功及失败样例。
- Produces: 自动化验收报告、服务使用说明和可复现发布检查。

- [ ] **Step 1: 写端到端主流程测试**

```ts
test('import, search, edit, history and export complete as one workflow', async ({ page }) => {
  await signInAsTestAdmin(page); // 仅测试环境使用合成数据和测试身份
  await page.getByRole('link', { name: '导入与导出' }).click();
  await page.getByLabel('选择 Excel 文件').setInputFiles(fixturePath('valid-502-columns.xlsx'));
  await expect(page.getByText('校验通过')).toBeVisible();
  await page.getByRole('button', { name: '确认导入' }).click();
  await expect(page.getByText('导入成功')).toBeVisible();
  await page.getByRole('link', { name: '住院记录' }).click();
  await page.getByLabel('全局关键字').fill('H001');
  await page.getByRole('button', { name: '查询' }).click();
  await page.getByRole('row', { name: /H001/ }).click();
  await page.getByLabel('体重').fill('69.0');
  await page.getByRole('button', { name: '保存记录' }).click();
  await expect(page.getByText('68.2 改为 69.0')).toBeVisible();
  await page.getByRole('button', { name: '返回记录列表' }).click();
  await page.getByRole('button', { name: '导出当前结果' }).click();
  await expectDownloadNamed(page, /^住院数据_\d{8}_\d{4}\.xlsx$/);
});
```

- [ ] **Step 2: 写失败原子性和空白保护 E2E**

测试必须导入包含重复住院号的文件，确认整批阻断且记录总数不变；随后导入已有住院号且体重为空的文件，确认数据库原体重保持不变。

- [ ] **Step 3: 验证三项端到端耗时上限**

在 Task 5 至 10 开发期间按 2 核、1 GB 整机内存、40 GB 系统盘的资源条件先用合成数据实测 Excel 解析、写入、导出生成及网络传输时间。后端分段计时用于定位瓶颈，最终按设计第 16.1 节在客户端用单调时钟测量。覆盖高填充率、不同精度、不同文件大小及冷、热缓存。按 200 Mbps 峰值估算，5 秒理论传输上限为 125 MB（十进制）。先测合成 Excel 文件上传下载耗时，若传输本身超限，记录环境瓶颈并评估带宽和部署位置，不能改为只测服务端。

| 用例 | 操作与断言 |
|---|---|
| AC-11 | 100,000 条 × 502 列下测关键词、日期、组合筛选、排序、翻页及空结果。触发至正确结果可操作的耗时 ≤ 5,000 毫秒。 |
| AC-12 | 使用 10,000 行 × 502 列分别测新增、更新、重复、警告和末行错误。新增前库内 90,000 条，更新前 100,000 条。上传至预检完成与确认至事务提交并显示成功两段相加 ≤ 5,000 毫秒，只扣人工等待。阻断批次须在同一时限内显示错误并提供清单，且零写入。 |
| AC-13 | 测筛选及 100,000 条 × 502 列全量导出。从点击到下载流结束 ≤ 5,000 毫秒，扣除人工保存选择时间。等待下载完成后校验文件内容，不以下载事件触发为完成。 |

记录操作系统、反向代理和应用共同运行时的内存余量。测量数据库、原值、历史、事务日志和临时文件在满量导入、重复导入及全量导出时的磁盘峰值。

分别在局域网和公网、四款目标浏览器记录逐次耗时、最大值、峰值内存、系统配置、带宽、时延、缓存、填充率及文件字节数。任何一次超时、数据不完整、精度变化或结果不正确均失败，缺少实测报告不得标记验收通过。

- [ ] **Step 4: 编写 Windows 三款浏览器和 macOS Safari 人工验收清单**

`docs/operations/server-usage.md` 必须包含：安装、启动、关闭、访问域名、服务器数据目录、无备份风险、标准导入、警告确认、错误清单、查询、筛选、编辑、未保存提示、版本冲突、修改历史、导出、连接中断和敏感数据保护。明确不包含打印、移动端和触屏适配。另附 Windows 浏览器与 Mac Safari 访问、远程接入和会话失效处理说明。

- [ ] **Step 5: 实现发布验证脚本**

verify_release.py 先核对测试进程和 Ubuntu 最终发布包内实际加载的 SQLite 版本，均须为 3.53.0，并将结果写入验收报告。随后执行资源、后端、Ruff、前端、构建、Playwright 和模板往返验证，在 Ubuntu 上运行 smoke_test.sh。执行 AC-11 至 AC-13 的端到端性能测试并输出逐次耗时。任一步失败或任一次超过 5,000 毫秒立即返回非零退出码。

- [ ] **Step 6: 执行全量自动化验证**

Run once on each test machine: `cd frontend && npx playwright install chromium firefox webkit`

Expected: Chromium、Firefox 和 WebKit 测试运行时安装成功。

Run: `python scripts/verify_release.py`

Expected: 输出字段数 502、数值 224、日期 14、18 分组完整、后端测试通过、前端测试通过、构建通过、E2E 通过、导出往返通过和三项性能测试逐次达标。

- [ ] **Step 7: 完成 Ubuntu 服务端、Windows 和 Mac 桌面客户端实测**

在 Ubuntu 云端部署环境执行 AC-01 至 AC-13。分别通过局域网和公网，在 Windows 上使用 Google Chrome、Firefox、Microsoft Edge，在 Mac 实机上使用 Safari 验证。重点检查 Excel 文件选择、错误清单下载、筛选、编辑保存、历史查询、导出和使用说明弹窗。记录系统、浏览器版本、通道、脱敏测试文件哈希与结果。Chromium 和 WebKit 自动化结果不能替代对应桌面浏览器实测，须单独记录 macOS 和 Safari 版本。

- [ ] **Step 8: 提交**

```bash
git add frontend/playwright.config.ts frontend/tests/e2e backend/tests/performance scripts/verify_release.py docs/operations/server-usage.md
git commit -m "test: add full clinical data acceptance workflow"
```

---

## 3. 实施顺序与检查点

| 检查点 | 完成任务 | 可独立验证的结果 |
|---|---|---|
| A 数据底座 | Task 1-4 | 502 字段字典、SQLite 宽表、回环 API、安全会话和测试框架 |
| B 数据进入 | Task 5-7 | Excel 预检、错误清单、差异预览和原子导入 |
| C 数据使用 | Task 8-10 | 查询筛选、详情编辑、永久历史和模板导出 |
| D 用户界面 | Task 11-14 | Carbon 列表、18 分组详情、导入导出完整交互 |
| E 服务器交付 | Task 15-16 | 三项 5 秒性能验收、云端部署、Ubuntu 服务端实测、四款桌面浏览器及两种访问方式验收 |

每个检查点结束时执行：

```bash
cd backend && python -m pytest -v
cd frontend && npm test
cd frontend && npm run build
```

从检查点 D 开始额外执行：

```bash
cd frontend && npm run e2e
```

## 4. 规格覆盖矩阵

| 规格章节 | 实施任务 |
|---|---|
| 产品范围、用户和运行环境 | Task 1、4、15、16 |
| 模板分析和 502 字段类型 | Task 2 |
| 总体架构和模块边界 | Task 1-4、11、15 |
| 数据模型、索引和版本冲突 | Task 3、8、9 |
| 全局检索、组合筛选、日期和排序 | Task 8、12 |
| Carbon UI、默认 7 列、18 分组和状态 | Task 11-14 |
| Excel 预检、警告、错误和空白保护 | Task 5-7、14 |
| 人工编辑和字段级修改历史 | Task 9、13 |
| 原模板 502 列导出 | Task 10、14 |
| 异常处理 | Task 4-10、11、14、15 |
| 安全、隐私和访问边界 | Task 4、11、15、16 |
| 性能、无障碍和四款桌面浏览器 | Task 11-16 |
| AC-01 至 AC-13 | Task 16 |

## 5. 明确不实施的内容

一期不含多用户、备份恢复、用户回滚、网页新增删除、批量编辑、打印、移动端、触屏适配、仪表盘、自定义列、字段收藏和附件上传。
