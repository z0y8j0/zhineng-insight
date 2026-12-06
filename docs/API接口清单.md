# API 接口清单

基础地址：`http://127.0.0.1:8010/api/v1`

接口统一返回：`{code,message,data,requestId}`。登录后前端通过 `Authorization: Bearer <token>` 调用受保护接口。完整 OpenAPI 可在后端启动后打开 `/docs`。

## 公共与认证

`GET /health`、`GET /api/v1/health`、`POST /auth/register`、`POST /auth/login`、`GET /auth/me`、`GET /agent/capabilities`

`POST /auth/register` 只创建 `personal` 普通账号，用户名为 4-32 位字母、数字、点、横线或下划线；密码为 4-12 位且只能使用字母或数字，纯字母、纯数字或字母数字组合均可。登录接口允许使用 4 位起的已有密码。管理员账号只能通过首次部署配置创建，不能自助注册。

## 岗位与图谱

`GET /overview`

`GET /jobs`、`GET /jobs/filters`、`GET /jobs/locations`、`GET /jobs/{role_id}`、`GET /jobs/{role_id}/aliases`、`GET /jobs/{role_id}/skills`、`GET /jobs/{role_id}/postings`、`GET /jobs/{role_id}/changes`

地区与薪资对接：

- `GET /jobs?location=杭州`：只返回杭州存在招聘证据的职业，`postingCount`、`salaryMedian`、`salaryRangeMin`、`salaryRangeMax` 和 `salarySampleCount` 使用杭州口径；不传 `location` 时使用全国口径。
- `GET /jobs/locations`：返回可选择城市，字段为 `value`、`label`、`postingCount`、`roleCount`。
- `GET /jobs/{role_id}?location=杭州`：返回该职业的杭州摘要、薪资分布和杭州引用 JD，同时保留全国 `cityMetrics` 供城市横向比较。
- 职业摘要新增 `marketScope`、`topCities[]`、`locationCount`、`salaryMedian`、`salaryRangeMin`、`salaryRangeMax`、`salarySampleCount`。
- 职业详情新增 `cityMetrics[]` 和 `salaryBuckets[]`。薪资统一为税前月薪元，中位数用于主指标，主流区间按有效薪资样本的 25% 和 75% 分位数计算。
- 正式数据应在 `JobPosting` 提供 `city_canonical`，薪资兼容 `salaryMonthlyMin/Max`、`salary_monthly_min/max`、`salary_min/max` 等字段；无法识别的薪资不参与统计。

`GET /graph/filters`、`GET /graph`、`GET /graph/nodes/{node_id}`、`GET /graph/nodes/{node_id}/neighbors`

## 动态演化

`GET /evolution/trends?roleId=...&granularity=year|month`

`GET /evolution/report?roleId=...&format=pdf`

`GET /evolution/compare`、`GET /evolution/candidates`

## 趋势预测（前端契约已完成，后端待接入）

`GET /forecasts/overview?horizon=1|3|5&scenario=conservative|baseline|growth`

统一返回职业热度 `occupations[]`、岗位能力要求 `skills[]`、新岗位候选 `emergingRoles[]`、行业热度 `industries[]` 和热门技能 `hotSkills[]`。预测点必须包含中值 `value`、下界 `lower`、上界 `upper` 和是否为历史观测 `observed`；结果必须包含模型版本、训练窗口、样本量和置信度。

后端接口尚未完成时，前端使用带有 `source=prototype` 标识的产品预览数据验证界面，不得作为赛题预测结论或正式报告数据。

## 解析、匹配和报告

`POST /jd/parse`

`POST /resumes`、`GET /tasks/{task_id}`、`PUT /resumes/{resume_id}/confirmation`

`POST /matching/manual`、`POST /matching/resume/{resume_id}`、`POST /matching/recommendations`

`POST /learning-paths`

`GET /reports/{report_id}`，报告详情支持 JSON、CSV 和 PDF 下载参数。

企业批量简历评估当前复用上述接口：每份文件依次调用 `POST /resumes`、轮询任务、确认解析结果并调用 `POST /matching/manual`。前端再按企业保存的技能/经验/学历权重统一计算排序分。正式部署建议新增受认证的批次接口，保存招聘岗位、候选归属、评分规则快照、处理状态和人工复核审计；未完成该后端扩展前，批量队列仅属于当前浏览器会话。

## 智能助理

`GET /agent/sessions`、`GET /agent/sessions/{session_id}`、`DELETE /agent/sessions/{session_id}`、`POST /agent/chat`

`POST /agent/chat` 返回 SSE 事件，工具调用范围由后端白名单控制。

## 管理台

以下接口需要管理员 Token：

`GET/POST /datasets`、`PUT /datasets/{dataset_id}`、`POST /datasets/{dataset_id}/sync`、`GET /datasets/{dataset_id}/revisions`

`GET /reviews`、`PATCH /reviews/{draft_id}`、`PUT /admin/role-definitions/{draft_id}`

`GET /admin/versions`、`POST /admin/versions/{version_id}/publish`、`POST /admin/versions/{version_id}/unpublish`、`POST /admin/versions/{version_id}/draft`

`GET /quality/summary`、`GET /quality/report`
