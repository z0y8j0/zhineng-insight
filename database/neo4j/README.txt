Neo4j 图谱恢复说明

文件：neo4j.dump
导出版本：Neo4j Enterprise 2026.05.0；存储格式兼容 Neo4j 5.14+。

恢复前：
1. 在 Neo4j Desktop 创建或选择本地 DBMS。
2. 确认数据库已停止，7474/7687 没有被该数据库监听。
3. 执行包内脚本：
   scripts\\restore-neo4j.ps1 -Neo4jHome "DBMS目录" -ReplaceExisting
4. 回到 Neo4j Desktop 启动数据库，并将密码写入 backend\\.env.local 的 NEO4J_PASSWORD。

脚本只会覆盖明确指定的 neo4j 数据库，且必须显式传入 -ReplaceExisting；不会删除其它数据库。
