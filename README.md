# 职能洞察 · Career Insight

连接岗位、技能与个人能力的职业分析平台。使用 Vue 3 + FastAPI 构建界面和业务接口，以 Neo4j 表达岗位能力关系，MySQL 保存账号、数据版本与评估报告。

![职业洞察首页](docs/screenshots/dashboard.png)

| 岗位检索与薪资分布 | 趋势与情景分析 |
| --- | --- |
| ![岗位库](docs/screenshots/jobs.png) | ![趋势预测](docs/screenshots/forecast.png) |

以上三张截图来自前端预览模式，使用仓库中的示例数据；完整业务模式连接自己的数据库。

| 网站登录页 | 管理端治理大屏 |
| --- | --- |
| ![网站登录页面](docs/screenshots/login.jpg) | ![管理端智能治理大屏](docs/screenshots/admin-governance.jpg) |

登录页与治理大屏为补充运行截图，界面及数据以截图时的版本为准。治理大屏展示数据资产、图谱质量、服务链路、复核发布与运行状态。

## 可以体验什么

- 岗位库：按城市、技能和方向筛选岗位，查看薪资分布与招聘证据。
- 能力图谱：探索岗位、技能之间的局部网络及来源。
- 能力诊断：简历解析、人岗匹配、能力差距及学习路径。
- 趋势分析：比较技能需求变化，查看预测情景与候选岗位信号。
- 数据治理：数据集登记、版本记录、人工复核和质量评估。

## 先体验界面

需要 Node.js 20+ 和 pnpm。在项目根目录执行：

```powershell
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

打开 <http://127.0.0.1:5175/>，在登录页点击“无需账号，直接体验”。可浏览首页、岗位库和趋势预测等预览页面，无需启动数据库。

## 完整本地部署

需要 Python 3.12、MySQL 8、Neo4j 和上述前端环境。

```powershell
.\scripts\setup-local.ps1
```

脚本会安装依赖、交互生成配置、导入 MySQL 表结构与共享数据，通过 `backend/scripts/init_mysql.py` 创建应用账户、执行 Alembic 迁移并初始化登录账号。

准备自己的 Neo4j 岗位图谱数据。若持有兼容的备份，可按 [恢复说明](database/neo4j/README.txt) 导入，再启动：

```powershell
.\scripts\start-local.ps1
```

前端：<http://127.0.0.1:5175/>；接口文档：<http://127.0.0.1:8010/docs>。详细步骤见 [使用说明](docs/使用说明与启动方法.txt)。

## 工程实现

| 层 | 实现 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Pinia、Element Plus、ECharts、Vite |
| 接口 | FastAPI、Pydantic，按角色区分个人端与管理端 |
| 认证 | PBKDF2 密码摘要、签名令牌与有效期校验 |
| 关系数据 | MySQL、SQLAlchemy、Alembic，保存报告与治理记录 |
| 图谱 | Neo4j，表达岗位、能力及招聘证据关系 |
| 部署 | PowerShell 配置、导入、启动和健康检查 |

初始化支持重复执行，连接 URL 对密码特殊字符编码。空库迁移测试覆盖从基线到当前版本的完整迁移链。

## 开发验证

```powershell
cd frontend
pnpm typecheck
pnpm build
```

配置好 `backend/.env.local`，在 `backend/` 下运行不依赖在线业务服务的回归测试：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mysql_setup.py tests/test_services.py -q
```

其他测试涉及数据库或运行中的 API，需先启动对应服务。[验证范围与截图来源](docs/verification.md)。

## 代码导航

| 路径 | 内容 |
| --- | --- |
| `frontend/src/` | 页面、组件、图表、状态及接口访问 |
| `backend/app/` | 接口、认证、数据模型和业务服务 |
| `backend/scripts/` | 数据库初始化与 API 冒烟检查 |
| `backend/alembic/` | 版本化数据库迁移 |
| `backend/tests/` | 服务与初始化回归测试 |
| `database/mysql/` | 表结构及脱敏共享数据 |
| `scripts/` | 本地配置与运行脚本 |

## 数据与后续工作

仓库保留配置示例、表结构和脱敏共享数据。Neo4j 数据需自备；本机密码、简历、报告、日志和备份不进入 Git。

后续计划：补充可重复生成的图谱示例数据、容器部署，以及预测结果的离线评估。

[API 清单](docs/API接口清单.md) · [模块说明](docs/模块结构与整体替换指南.md) · [数据边界](docs/数据与隐私说明.txt)
