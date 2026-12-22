# 攻击面地图（B 轮 · run-b-sample）

## 检测基线

| 项目 | 值 |
|---|---|
| 系统 / 被测版本 | mbank 手机银行 mini 模块（自构造样本）/ 本地文件，无 git |
| 审计起始日期 | 2026-12-22 |
| 覆盖模块 | 全部（mbank-account / mbank-transfer / mbank-statement / mbank-security，共 20 个源文件） |
| 不覆盖 | 网关（注释声称已验签，但代码未提供）、移动端、数据库 schema（表结构从 XML 反推） |
| 监管口径 | 香港（样本用于验证技术维度，不做条款映射） |
| C-RAF / PCICSO | 不适用（样本系统） |

## 模块清单

| 模块 | 对外入口数 | 鉴权方式 | 涉及资金 | 涉及个人信息 | 优先级 | 状态 |
|---|---|---|---|---|---|---|
| mbank-account | 2（login、account/detail） | `AuthInterceptor` + 白名单 3 条 | 是（余额） | 是（卡号） | 最高 | 已审 |
| mbank-transfer | 3（do、records、payee×3） | 同上 + `@PreAuthorize("hasRole('CUST')")` | 是 | 是 | 最高 | 已审 |
| mbank-statement | 1（download） | **白名单放行，无鉴权** | 否 | 是（回单） | 高 | 已审 |

## 接口-鉴权对照（100% 枚举）

| 方法 + URI | Controller#方法:行 | 需登录 | 角色 | 涉资金 | 备注 |
|---|---|---|---|---|---|
| POST /api/auth/login | AuthController#login:23 | 否（白名单） | - | 间接 | 返回 token |
| GET /api/account/detail | AccountController#detail:24 | 是 | CUST | 是 | cardNo 入 SQL |
| POST /api/transfer/do | TransferController#doTransfer:24 | 是 | CUST | 是 | 有 `@PreAuthorize` |
| GET /api/transfer/records | TransferController#records:31 | 是 | CUST | 否 | cardNo 无归属校验 |
| POST /api/payee/add | PayeeController#add:22 | 是 | CUST | 否 | custNo 取自 body |
| GET /api/payee/list | PayeeController#list:29 | 是 | CUST | 否 | 用登录态（正确） |
| POST /api/payee/delete | PayeeController#delete:35 | 是 | CUST | 否 | 仅按 id |
| GET /api/statement/download | StatementController#download:22 | **否（白名单）** | - | 否 | 路径拼接 |

## 四类全局配置

| 配置项 | 是否已获取 | 结论 |
|---|---|---|
| 鉴权拦截器 / 放行规则 | 是 | 白名单两处重复定义：`AuthInterceptor:23-27` 与 `WebMvcConfig:18-21`；均为 3 条 |
| 全局异常处理器 | 否 | 未提供，异常默认 500，未见堆栈回显证据，不据此定缺陷 |
| 参数校验全局生效 | 否 | 未见 `@Validated`，入参为裸 DTO/Map |
| 数据源与加密配置 | 是 | dev 明文 root/root；prod 用 `${DB_PASSWORD}` 环境变量 |

## 免鉴权端点 × 危险能力

| URI | 方法 | 白名单出处 | 落地实现 | 危险能力 | 前置 | 初判 |
|---|---|---|---|---|---|---|
| /api/auth/login | POST | AuthInterceptor:24、WebMvcConfig:19 | AuthController#login:23 | 发令牌（含验证码） | 无 | 中危候选 |
| /api/statement/download | GET | AuthInterceptor:25、WebMvcConfig:20 | StatementController#download:22 | 读服务器文件 | 无 | **高危候选（已确认 SEC-BANK-007）** |
| /actuator/health | GET | AuthInterceptor:26 | Spring Boot Actuator | 读运行状态 | 无 | 提示（仅 health） |

## 渠道与数据流

| 渠道 | 入口前缀 | 承载敏感数据 | 备注 |
|---|---|---|---|
| App API | /api/** | 卡号、余额、交易密码、流水 | Header 携带 Bearer token；token 由本模块自制且不验签 |
| 分享链接 | /api/statement/download | 电子回单文件 | 免登录 |
| 网关→业务 | 同一 HttpServletRequest | custNo | 注释称"网关已验签"，但本模块自行解析，未见验签代码 |

## 资金链路清单

| 链路 | 主流程入口 | 余额更新位置 | 幂等实现 | 风控调用点 |
|---|---|---|---|---|
| 行内转账 | POST /api/transfer/do | `TransferServiceImpl#execute:61`（覆盖式更新） | **无** | 仅单笔限额（:48），日累计未接入 |
