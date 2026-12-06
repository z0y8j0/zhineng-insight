职能洞察 · 本地部署分享包
版本：2026-08-08

这是可复制到另一台 Windows 电脑的本地部署包。它包含：
1. Vue 3 + Vite 前端源码
2. FastAPI 后端源码、Alembic 迁移和测试
3. 当前 Neo4j 图谱 dump
4. MySQL 应用库结构和脱敏共享数据
5. 首次配置、数据库恢复、启动、检查和停止脚本
6. API 清单、模块替换指南和数据边界说明

原始爬取数据、清洗全集、node_modules、Python 虚拟环境、缓存、日志、截图和本机上传简历没有放入此包。

最快开始：
1. 安装 Python 3.12、Node.js 20+、pnpm、MySQL 8 和 Neo4j Desktop 2026.05+。
2. 右键 PowerShell，以普通用户运行：scripts\setup-local.ps1
3. 在 Neo4j Desktop 中创建/选择实例并停止数据库，运行：
   scripts\restore-neo4j.ps1 -Neo4jHome "你的Neo4j数据库目录" -ReplaceExisting
4. 在 Neo4j Desktop 中启动数据库。
5. 运行：scripts\start-local.ps1
6. 浏览器打开：http://127.0.0.1:5175/

详细步骤见 docs\使用说明与启动方法.txt。
模块整体替换见 docs\模块结构与整体替换指南.md。
API 入口见 docs\API接口清单.md，也可打开 http://127.0.0.1:8010/docs。
