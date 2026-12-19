# DocPilot · 轨文智控

面向工程投标团队的 AI 标书工作台。导入历史技术标和招标文件，按章节查找原文，生成带引用的 Word 草稿，再逐项核对缺失资料和项目承诺。

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB) ![React](https://img.shields.io/badge/React-19-087EA4) ![FastAPI](https://img.shields.io/badge/API-FastAPI-009688) ![License](https://img.shields.io/badge/License-MIT-475569)

[产品预览](#产品预览) · [编制流程](#编制流程) · [技术架构](#技术架构) · [本地启动](#本地启动) · [参与贡献](CONTRIBUTING.md)

## 产品预览

[![文档管理与分类导入](assets/screenshots/Docpilot-index.png)](https://raw.githubusercontent.com/Yukibei/DocPilot/main/assets/videos/Docpilot.mp4)

点击封面或[下载演示视频（MP4，约 18 MB）](https://raw.githubusercontent.com/Yukibei/DocPilot/main/assets/videos/Docpilot.mp4)

| 知识库 · 逐条查看证据与复用限制 | 文档编辑器 · 对照引用与待补内容 |
| :---: | :---: |
| ![知识库章节与证据](assets/screenshots/Docpilot-know.png) | ![Word 草稿与引用](assets/screenshots/Docpilot-edit.png) |

## 编制流程

历史方案里的施工方法可能适用于新项目，但原来的工期和人员承诺需要重新确认。DocPilot 将资料来源和复用条件一起展示，方便编制人员判断哪些内容能写进新标书。

| 工作环节 | 在工作台中完成的任务 |
| --- | --- |
| 归档资料 | 按资料类型导入文档，沿章节树查看段落和表格切片。 |
| 拆解招标要求 | 查看招标条款与风险，回到原文核对响应范围。 |
| 筛选证据 | 检索相关段落，区分需原文引用的要求、旧项目事实和可复用的方法。 |
| 起草技术响应 | 根据检索证据组织章节，检查引用编号和标红的资料缺口。 |
| 复核交付 | 查看校验结果，切换文档版本，预览并下载 Word 文件。 |

生成内容仅供起草。提交前请人工核对强制条款、人员资质、工程量和工期。

## 技术架构

```mermaid
flowchart LR
  UI["React 19 · TypeScript"] -->|/api| API["FastAPI"]
  API -->|项目与任务记录| DB[(PostgreSQL)]
  API -->|提交任务| R[(Redis)]
  R --> W["后台 Worker"]
  W --> DB
  API --> K["知识检索与章节生成"]
  K <--> Q[(Qdrant)]
  K -. 模型调用 .-> M["兼容 OpenAI 的接口"]
  API --> D["Word 编辑与预览"]
  D --> F["本地工作区"]
  D -. 格式转换 .-> L["LibreOffice"]
```

- **证据定位**　[知识库模块](backend/app/modules/knowledge)保留章节路径、切片位置和复用标签。生成时可以沿引用回查原文，复核表格中的具体要求。
- **任务处理**　[任务模块](backend/app/modules/tasks)将后台执行与 HTTP 请求分开，结合数据库任务记录和 Redis 队列跟踪处理进度。
- **文件存储**　默认使用本地文件系统。Compose 同时启动 MinIO，供可选的 S3 存储使用。处理旧版 Word 或生成 PDF 预览需安装 LibreOffice。DWG 转换需另配 `CAD_ODA_CONVERTER`，DXF 可直接解析。

## 本地启动

准备 Git、Bash、Docker Compose v2、Python 3.12、uv、Node.js 22 和 npm。以下命令在独立的本地开发环境执行。后端监听所有网卡，请限制外部访问。

### 首次安装

```bash
git clone https://github.com/Yukibei/DocPilot.git
cd DocPilot
bash scripts/infra/init-env.sh
bash scripts/infra/start.sh
bash scripts/backend/setup.sh
bash scripts/frontend/setup.sh
source deploy/compose/.env
sed "s|^REDIS_URL=.*|REDIS_URL=redis://:${REDIS_PASSWORD}@127.0.0.1:${REDIS_PORT}/0|" backend/.env.example > backend/.env
bash scripts/backend/db/migrate.sh
```

仅在新克隆的目录执行以上步骤。初始化脚本生成本机凭据，重定向会覆盖 `backend/.env`，迁移会修改数据库结构。已有环境请保留两份配置并先备份数据库。

使用 AI 生成前，在 `backend/.env` 填写 `OPENAI_BASE_URL`、`OPENAI_MODEL` 和 `OPENAI_API_KEY`。外部模型可能接收文档片段并产生费用，请使用获准外发的资料。

### 创建开发管理员

下列命令会写入组织和项目空间，并**重置同组织下同邮箱账号的密码**。只在独立开发库执行，输入至少 12 位密码。

```bash
read -rsp '管理员密码: ' admin_password
printf '\n'
printf '%s\n' "$admin_password" | bash scripts/backend/db/seed-dev.sh --yes --admin-email admin@example.com
unset admin_password
```

### 日常运行

在仓库根目录打开两个终端。首次安装后可跳过第一行。

```bash
bash scripts/infra/start.sh
bash scripts/backend/worker/start.sh
bash scripts/backend/start.sh
```

第二个终端启动前端。

```bash
bash scripts/frontend/start.sh
```

打开 [工作台](http://127.0.0.1:5173)，使用组织标识 `docpilot`、邮箱 `admin@example.com` 和刚设置的密码登录。[接口文档](http://127.0.0.1:8001/docs)可查看请求格式。日志位于 `logs/`。

停止前台进程可按 Ctrl+C，再从仓库根目录执行以下脚本。

```bash
bash scripts/frontend/stop.sh
bash scripts/backend/stop.sh
bash scripts/backend/worker/stop.sh
bash scripts/infra/stop.sh
```

## 项目结构

| 目录 | 职责 |
| --- | --- |
| [frontend/src](frontend/src) | 工作台、知识库和编辑器界面 |
| [backend/app](backend/app) | API、业务模块、文档处理和基础设施适配 |
| [backend/migrations](backend/migrations) | 数据库迁移与开发账号初始化 |
| [deploy/compose](deploy/compose) | 本地数据库、队列、向量库和对象存储 |
| [scripts](scripts) | 环境准备、服务启停与检查脚本 |
| [backend/tests](backend/tests) · [frontend/tests](frontend/tests) | 后端用例与浏览器交互场景 |

## 贡献与许可

欢迎提交可复现的文档解析、引用定位或排版问题。请先阅读[贡献指南](CONTRIBUTING.md)。原创代码采用 [MIT 许可](LICENSE)，第三方组件沿用各自的许可证。
