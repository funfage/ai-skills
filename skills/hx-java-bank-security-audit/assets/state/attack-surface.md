# 攻击面地图（Phase 1 产物）

> 用法：Phase 1 结束、每开一个新模块前更新本文件。后续所有批次只读这一段，不要去翻源码重新测绘。
> 保持精简：一个模块 1–3 行，不要贴代码。全表建议 ≤200 行。

## 检测基线

| 项目 | 值 |
|---|---|
| 系统 / 被测版本 | {系统名} / {分支}@{commit 短哈希} |
| 审计起始日期 | {YYYY-MM-DD} |
| 覆盖模块 | {module-a, module-b, …} |
| 不覆盖（显式划界） | {前端 / 移动端 / 网关配置 / 第三方系统} |
| 监管口径 | {香港 / 香港+内地 / 内地} |
| 是否 C-RAF 范围内 / 内在风险等级 | {是·高 / 否} |
| 是否 PCICSO 指定营运者 | {是 / 否 / 待确认} |

## 模块清单

| 模块 | 对外入口数 | 鉴权方式 | 涉及资金 | 涉及个人信息 | 优先级 | 状态 |
|---|---|---|---|---|---|---|
| mbank-transfer | {n} | {全局拦截器 / Spring Security / 自研注解 / 未见} | 是 | 是 | 最高 | 未开始 |
| mbank-account | {n} | {} | 否 | 是 | 高 | 未开始 |

## 接口-鉴权对照（必须 100% 枚举）

| 模块 | HTTP 方法 + URI | Controller#方法 | 需登录 | 角色/权限 | 涉资金 | 备注 |
|---|---|---|---|---|---|---|
| mbank-transfer | POST /api/transfer/do | TransferController#doTransfer | 待确认 | - | 是 | 拦截器未提供 |

## 四类全局配置（缺失会一次造成几十个接口沦陷）

| 配置项 | 是否已获取 | 结论 |
|---|---|---|
| **安全组件是否存在**（`spring-boot-starter-security` 依赖 / `SecurityFilterChain` / 被注册的 `HandlerInterceptor` / **链内规则是否全域 permitAll 且无认证入口**） | {是/否} | {三者皆无 = 整站默认放行；链存在但 `permitAll("/**")` 且无 `formLogin`/`httpBasic`/自定义 Filter = 名义鉴权、实际全放行，同样把全部接口填入免鉴权表} |
| 鉴权拦截器 / Security 放行规则（permitAll、白名单） | {是/否} | {放行了哪些路径} |
| 全局异常处理器（是否回传堆栈） | {是/否} | {} |
| 参数校验是否全局生效（`@Validated`） | {是/否} | {} |
| 数据源/加密配置（密钥来源） | {是/否} | {} |

## 免鉴权端点 × 危险能力（白名单必须逐条落到实现类，不可只抄 URI）

> 这张表是最高收益的攻击面：实测中高发包点里过半来自"白名单 URI + 有副作用的实现"。抄 URI 不算完成，必须找到落地方法并标注危险能力。

| URI | 方法 | 白名单出处（文件:行） | 落地实现（类#方法:行） | 危险能力 | 前置条件 | 初判 |
|---|---|---|---|---|---|---|
| /admin/register | POST | application.yml:46 | UmsAdminController#register:47 | 建账号（启用态）/ 账号探测 | 无 | 高危候选 |
| /sso/getAuthCode + /sso/updatePassword | GET + POST | application.yml:33 | UmsMemberController#getAuthCode:74 / #updatePassword:82 | **重置凭证**（验证码直接回显 + 免鉴权改密） | 无 | 严重候选 |
| /upload | POST | application.yml:49 | OssController#upload:42 | 写对象存储 / 公开可读 | 无 | 高危候选 |
| /actuator/** | 全 | application.yml:43 | Spring Boot Actuator | 读配置、线程栈、heapdump | 无 | 取决于 exposure 配置 |
| /druid/** | 全 | application.yml:44 | Druid StatViewServlet | 读 SQL / 表结构 / 会话 | 默认口令？ | 中危候选 |

**危险能力取值**（只认这七类，避免写成"可能存在风险"）：建账号 / **重置凭证或自助改密** / 写文件或对象 / 发签名或令牌 / 读敏感数据 / 执行命令或脚本 / 改配置或状态。

> "重置凭证或自助改密"专指：注册、登录、发/校验验证码、找回密码、改密、换绑手机号。这类接口的危害不是"多一个账号"，而是"**把别人的口令改成自己知道的值**"，归入其他六类都会被低估。判断三问：验证码发给谁（持卡人预留号 / 任意输入号）、验证码是否回显在响应体、校验后是否一次性删除。

**收尾自查**：白名单每一条都能在这张表里找到对应行；找不到落地方法的，写进 `open-questions.md` 而不是留空。

## 需登录接口 × 是否校验归属（维度 3 的固定产物）

> 先判授权模式，再填这张表：
> - 工程定义了 `DynamicSecurityService` / 资源表（逐 URL 授权）→ 越权看"资源是否配错/缺失"，框架层已兜住一部分；
> - 只写了 `anyRequest().authenticated()`（无资源级授权）→ 框架只保证"已登录"，**归属校验必须在 Service 逐个人工核对**。
>
> 最常见的形态是同模块里"有的方法写了 `memberId` 比对、有的漏了"，所以必须逐个列，不能抽样。

| 接口（方法 + URI） | Controller#方法:行 | 落地 Service#方法:行 | 是否校验归属 | 判定 |
|---|---|---|---|---|
| POST /order/paySuccess | OmsPortalOrderController#paySuccess:51 | OmsPortalOrderServiceImpl#paySuccess:253 | 否（连支付凭证都未校验） | 严重候选 |
| GET /order/detail/{id} | OmsPortalOrderController#detail:87 | OmsPortalOrderServiceImpl#detail:396 | 否 | 中危候选 |
| POST /order/confirmReceiveOrder | OmsPortalOrderController#confirmReceiveOrder:103 | OmsPortalOrderServiceImpl#confirmReceiveOrder:337 | 是（L340 比对 memberId） | 已排查 |

**收尾自查**：所有"按 id 直取"的接口（`selectByPrimaryKey`、`getById`、`findById`）都必须出现在本表；凡本表标记为"否"的，进 Phase 2 维度 3 复核，不得直接跳过。

## 渠道与数据流

| 渠道 | 入口前缀 | 承载的敏感数据 | 备注 |
|---|---|---|---|
| {后台 Web / App API / MQ / 定时任务 / 对象存储} | {/admin/**} | {账号、订单、卡号} | {是否带 Cookie、是否 Header 携带令牌} |

## 资金链路清单（优先全量审）

| 链路 | 模块 | 主流程入口 | 余额更新位置 | 幂等实现 | 风控调用点 |
|---|---|---|---|---|---|
| 行内转账 | mbank-transfer | {} | {} | {} | {} |
