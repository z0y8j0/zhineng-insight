MySQL 应用库恢复说明

01-schema.sql：career_insight 数据库和全部表结构，不含业务个人数据。
02-shared-data.sql：数据集登记、版本、评测、岗位定义草稿和复核记录。

首次配置脚本会自动导入两个文件并运行 Alembic。若需手动重导：
scripts\\import-mysql.ps1

脚本会询问 MySQL root 密码。应用运行账户和密码来自 backend\\.env.local，不要把 root 密码写入文件。
