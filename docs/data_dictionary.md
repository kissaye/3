# 数据字典 + 字段口径（Phase 1）

> 本文定义系统落地的字段口径与枚举值，方便后续系统对接。

## 1) 项目基础信息表 `project_base`
- `project_id` 项目唯一ID
- `project_name` 项目名称
- `project_type` 项目类型（科研/教学/大创/其他）
- `dept_id` 院系ID
- `leader_id` 项目负责人ID
- `start_date` 项目开始日期
- `end_date` 项目结束日期
- `risk_level` 风险等级（低/中/高）
- `status` 项目状态（在研/已结题/暂停）

## 2) 预算总表 `budget_total`
- `budget_id` 预算ID
- `project_id` 项目ID
- `base_budget_total` 基础预算总额
- `adjustment_ratio` 调整系数
- `adjust_budget` 弹性预算
- `approved_budget_total` 批准预算总额
- `approval_date` 批准日期
- `adjust_reason` 预算调整原因
- `adjust_date` 预算调整日期

## 3) 预算分项表 `budget_item`
- `budget_item_id` 预算分项ID
- `budget_id` 预算ID
- `cost_category` 费用类别
- `base_amount` 基础预算金额
- `approved_amount` 批准金额
- `calc_formula` 计算依据说明
- `data_source` 数据来源

**费用类别枚举**
- `personnel` 人员经费
- `equipment` 设备采购费
- `travel` 差旅交通费
- `meeting` 会议/活动费
- `office` 其他办公耗材

## 4) 支出明细表 `expense_detail`
- `expense_id` 支出ID
- `project_id` 项目ID
- `cost_category` 费用类别
- `amount` 支出金额
- `expense_date` 支出时间
- `payee` 收款方
- `pay_method` 支付方式
- `budget_item_id` 对应预算分项
- `status` 支出状态（有效/调整/退回）
- `change_doc_id` 变更审批单ID

## 5) 凭证表 `voucher`
- `voucher_id` 凭证ID
- `expense_id` 支出ID
- `voucher_type` 凭证类型（发票/审批截图/银行记录）
- `file_hash` 文件哈希
- `file_path` 存储路径
- `issue_date` 开具日期
- `amount` 凭证金额

## 6) 多模态证据表 `multimodal_evidence`
- `evidence_id` 证据ID
- `expense_id` 关联支出ID
- `evidence_type` 类型（image/audio）
- `feature_hash` 特征哈希
- `extracted_info` 提取信息（人数/场地/关键词）
- `confidence` 置信度

## 7) 存证表 `audit_hash`
- `proof_id` 存证ID
- `expense_id` 支出ID
- `voucher_hash` 凭证哈希
- `multimodal_hash` 多模态特征哈希
- `chain_time` 上链时间
- `chain_tx_id` 交易ID

## 8) 执行率统计表 `execution_rate`
- `stat_id` 统计ID
- `project_id` 项目ID
- `cost_category` 费用类别或 `overall`
- `period_type` 周期类型（月/季/年/项目周期）
- `period_start` 起始日期
- `period_end` 结束日期
- `budget_amount` 预算金额
- `valid_expense` 有效支出
- `execution_rate` 执行率
- `status` 预警状态（正常/预警）
- `anomaly_reason` 异常原因
