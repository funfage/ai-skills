# 待确认清单（上下文缺口）

> 用法：一发现"缺材料导致无法判定"就记一行，并在下一轮开头主动向用户索取。**不要闷着往下猜。**
> 提问要具体到文件与方法，不写"请提供更多代码"。

| 序号 | 疑点 | 缺失材料 | 缺了无法判定什么 | 影响接口/模块 | 建议提供方 | 状态 |
|---|---|---|---|---|---|---|
| 1 | 接口是否裸奔 | `WebSecurityConfig`、`AuthInterceptor` 实现、`addInterceptors` 与 `excludePathPatterns` | 12 个接口是否需要登录、白名单范围 | mbank-transfer | 转账组 | 待提供 |
| 2 | Mapper 是否存在注入 | `*Mapper.xml`（当前只有接口） | 3 个 String 入参的 statement 是否用 `${}` | mbank-account | 账户组 | 待提供 |
| 3 | Actuator / Swagger 是否暴露 | `application-prod.yml` 的 `management.endpoints` 段 | 生产是否开放 `/actuator/env`、`/heapdump` | 全系统 | 运维 | 待提供 |

## 提问模板

> 请提供 {模块} 的 {具体文件名 / 配置段}，用于判定 {具体问题}。目前缺少它，{n} 个接口只能定"疑似"。
