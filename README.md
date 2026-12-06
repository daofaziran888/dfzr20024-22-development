# 古籍数字化修复管理平台

图书馆登记古籍、管理修复工序与扫描批次，追踪每册从入库到数字化的全流程。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 古籍登记 | `book` | 古籍 | 书名、著者、版本年代 |
| 修复工序 | `restore` | 修复单 | 古籍编号、损坏描述、修复方案 |
| 纸页检测 | `paper_test` | 检测记录 | 古籍编号、页号、纤维成分 |
| 扫描批次 | `scan_batch` | 扫描批 | 古籍编号、扫描页数、分辨率、批次编号（支持扫描页清单导入） |
| 扫描明细 | `scan_page` | 扫描页 | 古籍编号、页号、图像标识、分辨率、批次来源、验收结果 |
| 扫描明细导入 | `scan_import` | 导入批次 | 扫描批、清单文件、逐行验收结果（通过/待复核/跳过/失败） |
| 版本比对 | `version_diff` | 比对记录 | 古籍编号、对照版本、异文条数 |
| 库房管理 | `storage` | 库房位置 | 库房编号、架号、层号 |
| 调阅记录 | `lend` | 调阅单 | 古籍编号、调阅人、调阅目的 |
| 专家鉴定 | `expert` | 鉴定单 | 古籍编号、鉴定领域、指派专家 |
| 损坏报告 | `damage` | 损坏记录 | 古籍编号、损坏类型、发现日期 |
| 数字发布 | `publish` | 数字版本 | 古籍编号、刊行页范围、开放范围、刊行证据快照 |
| 编目扩展 | `catalog` | 编目条目 | 古籍编号、分类号、主题词 |
| 读者反馈 | `feedback` | 反馈记录 | 古籍编号、反馈内容、反馈人 |
| 经费项目 | `grant` | 项目档案 | 项目名称、经费来源、金额 |
| 展览策划 | `exhibit` | 展览活动 | 展览主题、展品数量、开展日期 |
| 保险登记 | `insurance` | 保险单 | 古籍编号、保险公司、保额 |
| 释读记录 | `transcript` | 释读稿 | 古籍编号、原文段落、释读结果 |
| 温湿度监控 | `temp_monitor` | 环境数据 | 库房编号、记录时间、温度 |
| 缩微拍摄 | `microfilm` | 缩微胶卷 | 古籍编号、胶卷编号、拍摄帧数 |
| 装帧修复 | `bind_repair` | 装帧记录 | 古籍编号、装帧类型、修复材料 |
| 应急方案 | `emergency` | 应急记录 | 方案名称、适用场景、演练日期 |

## 扫描明细导入与刊行工作流

扫描批次不再只登记页数和分辨率，扫描人员可在「扫描批次」选择扫描批后上载扫描页清单
（CSV，必含列：`古籍编号,页号,图像标识,分辨率`），系统逐行校验并生成扫描页验收清单。

### 校验与验收规则

- 每行校验所属古籍（必须存在且属于所选扫描批，乙册同页不能混入甲册）、页号（正整数）、
  图像标识（全局唯一）、分辨率（`600dpi` 形式且与批次登记一致）。
- 部分错误不影响其他行，导入结果逐行给出失败原因，可在「扫描明细导入」下载可核查的验收明细 CSV。
- 同一页有两份扫描时各自保留批次来源：无争议新书页导入即验收通过；重扫替换已有验收来源的
  新图进入「待复核」，经「复核通过/复核驳回」处理，撤回为终态。
- 补传原文件按（扫描批、图像标识）幂等跳过，已成功验收的图像不会被新增第二次。

### 数字发布刊行

- 发布页按扫描页验收清单逐页列出「已验收可刊行版本」与「待复核替换来源」，
  只有已验收扫描页可刊行，待验收图像不能直接刊行。
- 同页存在多个已验收独立版本时须显式选择，系统不会把新图静默改为原刊行采用来源。
- 提交刊行时冻结当时所用扫描页清单为「刊行证据快照」；之后补扫、复核或撤回未采用来源
  都不改写历史刊行版本，证据可在数字版本上回查（含当前状态对照）。

### 工作流接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/scan/batches/{batch_id}/import` | 上载清单 CSV（multipart），返回逐行验收结果 |
| GET | `/api/scan/batches/{batch_id}/imports` | 某扫描批的历次导入事件 |
| GET | `/api/scan/imports/{import_id}` | 单次导入的逐行明细 |
| GET | `/api/scan/imports/{import_id}/download` | 下载逐行验收明细 CSV |
| GET | `/api/scan/pages/checklist` | 扫描页验收清单（按古籍/扫描批过滤） |
| GET | `/api/publish/eligible/{book_code}` | 逐页可刊行版本与待复核来源 |
| POST | `/api/publish/evaluate` | 刊行申请受理评估（能否直接依据无争议验收页办理） |
| POST | `/api/publish/submissions` | 确认刊行范围并提交，冻结证据快照 |
| GET | `/api/publish/submissions/{entry_id}/evidence` | 回查历史刊行所用扫描页清单 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
