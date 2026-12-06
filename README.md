# 职能洞察

基于 Vue 3、FastAPI、Neo4j 和 MySQL 的岗位与能力分析项目，提供岗位检索、知识图谱、趋势分析、能力匹配、人才评估与数据治理等功能。

## 项目结构

| 目录 | 内容 |
| --- | --- |
| `frontend/` | Vue 3 + TypeScript + Vite 前端，使用 Element Plus、Pinia 和 ECharts |
| `backend/app/` | FastAPI 接口、认证、数据库访问及业务服务 |
| `backend/alembic/` | MySQL 数据库迁移 |
| `backend/tests/` | 后端测试 |
| `database/mysql/` | MySQL 表结构与原部署包中的脱敏共享数据 |
| `database/neo4j/` | Neo4j 数据恢复说明 |
| `scripts/` | Windows 本地配置、数据库导入、启动、检查及停止脚本 |
| `docs/` | 部署方法、API 清单、功能说明及数据边界 |

## 运行环境

- Windows / PowerShell
- Python 3.12
- Node.js 20+ 与 pnpm
- MySQL 8
- Neo4j Desktop 2026.05+；数据库版本兼容要求见 [恢复说明](database/neo4j/README.txt)

## 本地运行

1. 安装上述依赖，准备本地 MySQL 和 Neo4j 实例。
2. 参考 `backend/.env.example` 与 `frontend/.env.example`，分别创建 `.env.local`，填写本机数据库连接和登录配置。
3. 在 `backend/` 中创建 Python 虚拟环境并安装 `requirements.txt`；在 `frontend/` 中执行 `pnpm install --frozen-lockfile`。
4. 按 [使用说明与启动方法](docs/使用说明与启动方法.txt) 导入 MySQL 数据并执行迁移。脚本 `setup-local.ps1` 引用的 `backend/scripts/init_mysql.py` 在当前部署包中缺失，首次配置脚本需要补齐该文件后才能完整执行。
5. 准备岗位图谱数据并启动 Neo4j。如使用原本地部署包，可将保留在本机的 `database/neo4j/neo4j.dump` 放入同一路径后，按恢复说明导入。
6. 在项目根目录运行：

   ```powershell
   .\scripts\start-local.ps1
   ```

默认前端地址：<http://127.0.0.1:5175/>；后端接口文档：<http://127.0.0.1:8010/docs>。

GitHub 仓库不包含 Neo4j 数据库备份；仅克隆源码不会自动获得岗位图谱数据。原部署包中的 `README.txt` 和文档描述的是完整本地分享包，涉及备份文件的步骤需要自行准备数据。

## 开发检查

前端类型检查：

```powershell
cd frontend
pnpm typecheck
```

后端测试位于 `backend/tests/`。运行前需安装测试依赖，并按 `.env.example` 配置环境；涉及数据库或正在运行的 API 的测试还需要相应服务。

## 相关文档

- [API 接口清单](docs/API接口清单.md)
- [模块结构与整体替换指南](docs/模块结构与整体替换指南.md)
- [前端产品与预测功能说明](docs/前端产品与预测功能说明.txt)
- [数据与隐私说明](docs/数据与隐私说明.txt)

`.env.local`、本机上传文件、报告、日志、依赖目录和数据库备份均由 `.gitignore` 排除。公开仓库中只保留配置示例；运行时请自行设置数据库密码、登录密码和 `AUTH_SECRET`。
