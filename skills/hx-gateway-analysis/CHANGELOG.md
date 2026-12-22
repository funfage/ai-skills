# 变更记录

## 0.1.1 — 2026-12-22

补上演示中发现的检查缺口。

- **新增「跨模块追一跳」规则**（`references/blocking.md` 第二节）：过滤器里出现 `xxxService.xxx()` 封装调用时，必须追进实现确认底层 API，网关模块内扫描无命中不等于无阻塞
- 附跨模块定位命令、四类「伪异步」封装判读表，以及 RuoYi-Cloud 实证（`AuthFilter.java:59` → `RedisService.java:27` 的 `RedisTemplate`，2 跳）
- 输出要求收紧：每条阻塞结论必须写明追了几跳、在哪一层确认，只写「疑似阻塞」不算完成分析
- `SKILL.md` 阶段三同步加入该步骤

## 0.1.0 — 2026-12-22

首版。面向 Spring Cloud Gateway 网关项目的接手分析，与面向 MVC 业务项目的通用架构分析区分开。

- **核心取向**：不套用 Controller→Service→Mapper 三层模板，改为「按 `Ordered` 排序的过滤器链」模型，进入与退出顺序互为逆序
- **阶段一 职责盘点**：依赖矩阵判读（发现/负载均衡/限流/熔断/鉴权/跨域）、路由表抽取、自定义扩展清单；给出 `actuator/gateway/routes` 运行时取证方式
- **阶段二 过滤器链还原**：内置过滤器 order 常量表（-1 / 10000 / 10100 / MAX-1）、执行顺序表、pre/post 判定法、异常短路路径表、五类高频顺序错误
- **阶段三 阻塞审查**：EventLoop 阻塞源清单（`block()`、JDBC、同步 HTTP、`sleep`、锁）、响应式语义陷阱（漏 `then`、火后不管 `subscribe`、`ErrorWebExceptionHandler` 用错）、修复模式与 `boundedElastic` 的边界说明
- **阶段四 改造**：限流/鉴权/灰度/熔断的前置确认与坑；Spring Boot 3.x 与 Gateway 4.x 的配置前缀差异，明确标注 Hystrix 已停更
- **交付规范**：报告骨架、结论摘要先行、静态与运行时结论分区；可视化只允许手写内嵌 SVG，禁止引用 CDN（内网离线可打开）
- **工程**：自包含 `scripts/package_skill.py`（不依赖仓库内其它 skill，也不依赖 PyYAML）；`tests/test_package.py` 校验 frontmatter 契约、参考文件、离线约束与打包产物
