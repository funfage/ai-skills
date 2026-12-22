# 已排查项（B 轮）

> 本轮的"陷阱"全部落在这张表里：它们看起来危险，过三问后确认不成立。**排除理由写得越具体，下一轮越不会重复劳动。**

| # | 候选点 | 位置 | 三问结论 | 处理 |
|---|---|---|---|---|
| X1 | `@PreAuthorize("hasRole('CUST')")` 会不会因为未开启方法级安全而失效 | `TransferController:23`、`MethodSecurityConfig:7` | `@EnableMethodSecurity(prePostEnabled = true)` 存在；且 `AuthInterceptor:47-49` 在通过拦截后写入 `ROLE_CUST`，注解能取到权限 → 生效 | 撤销（本轮唯一"注解看似没生效"的陷阱） |
| X2 | `ORDER BY ${sortField}` 是否注入 | `TransferRecordMapper.xml:14` | sortField 由 `TransferServiceImpl:78` 经 `SortField.of()` 枚举白名单映射，非法值回落 `CREATE_TIME`；控制器入参 `sort` 只作为枚举键使用，不进入 SQL | 撤销 |
| X3 | `SELECT *` 是否把口令字段带到前端 | `AccountMapper.xml:16`、`AccountController:29` | 响应体是 `AccountVO`（`AccountVO:15-17` 卡号掩码、只暴露余额），`loginPwd/tradePwd` 不出现在响应中 | 撤销（但注入本身仍成立，见 SEC-BANK-001） |
| X4 | 已有 `selectByCardNoForUpdate` 与 `sumToday`，是否可认为并发与限额已防护 | `AccountMapper.java:18`、`TransferRecordMapper.java:17` | 两个方法**从未被任何调用方使用**（全仓检索仅定义与 XML 实现）。存在但未接入 ≠ 防护，按"无防护"认定 | 撤销该"防护"假设，反向作为 SEC-BANK-005/009 的证据 |
| X5 | `application-dev.yml` 里 `root/root` 是否算明文口令缺陷 | `application-dev.yml:5-6` | 仅 dev profile；prod 使用 `${DB_USER}/${DB_PASSWORD}` 环境变量注入 | 降为提示，不占缺陷名额 |
| X6 | `application.yml` 是否关闭了异常栈 | 未提供全局异常处理器 | 无证据表明会回传堆栈，不臆造框架默认行为 | 不计入（见 open-questions Q3） |
| X7 | `JwtUtil.create` 的签名段是固定字符串 `signature-placeholder` | `JwtUtil:22` | 生产签发逻辑若也如此，则令牌天然不可验签；但从注释看本模块只做透传，签发责任在网关，签发代码未提供 | 不计入独立缺陷，并入 SEC-BANK-002 的影响说明 |
| X8 | `spring.mvc.throw-exception-if-no-handler-found` | `application.yml:8` | Boot 3 下该配置已废弃（由 `spring.web.resources` 行为替代），属质量问题 | 不计入 |
