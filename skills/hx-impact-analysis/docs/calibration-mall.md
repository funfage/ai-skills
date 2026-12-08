# mall 真实变更校准记录

## 校准对象

- 仓库：`macrozheng/mall`
- 变更：`dcaa93b` 支付订单金额改为从数据库订单表中获取
- 基线：`dcaa93b^`（`9bfc2fd`）
- 变更文件：4 个
  - `OmsPortalOrderService.java`
  - `AlipayServiceImpl.java`
  - `OmsPortalOrderServiceImpl.java`
  - `application-dev.yml`

## 人工预期影响

- `AlipayController` 的 `pay`、`webPay` 接口；
- `AlipayServiceImpl` 的两个支付方法；
- `OmsPortalOrderService#getOrderByOrderSn` 的调用方；
- `paySuccessByOrderSn` 支付成功逻辑；
- `AlipayConfig.returnUrl` 及 `application-prod.yml` 对应配置；
- `CancelOrderReceiver`、`OrderTimeOutCancelTask` 对订单服务的依赖；
- 支付回调链路需要回归。

## 首轮结果

- 影响点 29 个，P0 6 个；
- 问题：
  - 方法接口定义行被当成调用方；
  - `import` 行被当成调用方；
  - `alipay.returnUrl` 只匹配完整键，未找到 `AlipayConfig` 和 `getReturnUrl()`；
  - 类级引用噪声偏多。

## 校准修正

1. 跳过 `import`/`package` 和方法声明行；
2. 配置键同时检索完整键和叶子键，忽略大小写；
3. YAML 配置按缩进还原完整键路径，例如 `alipay.returnUrl`；
4. 方法声明、接口签名不再计为调用方。

## 校准后结果

- 影响点 25 个，P0 3 个；
- 能识别：
  - `AlipayController` 的支付入口；
  - `AlipayServiceImpl` 的 `pay`/`webPay` 调用；
  - `getOrderByOrderSn`、`paySuccessByOrderSn` 调用；
  - `AlipayConfig`、`application-prod.yml` 和 `AlipayServiceImpl` 中的 `returnUrl` 引用；
  - 定时任务/取消订单组件对订单服务的依赖。

## 仍存在的缺口

- 类级检索仍会保留部分宽泛引用，后续用 JavaParser 精确到方法调用；
- MyBatis XML 与表级影响需要再用包含 Mapper 的变更校准；
- 前端、跨仓调用、MQ 消费方、配置中心实际值未覆盖；
- 未执行编译、单测和静态扫描。

## 第二个校准：库存问题修复

- 变更：`0abe053` 库存问题修复
- 文件：`PortalOrderDao.java`、`OmsPortalOrderServiceImpl.java`、`PortalOrderDao.xml`
- 首轮问题：
  - XML 标签 `<update id="...">` 中的 `id` 被误识别为表名；
  - `document/sql/mall.sql` 中的建表语句被当成 P0 运行时影响；
  - 同一张表在文档中重复出现，噪声过多。
- 校准修正：
  - XML 标签行不参与表名提取；
  - 文档/建表脚本降为 P2；
  - 每个文件对同一符号最多保留 3 条表引用。
- 校准后：
  - 影响点 46 个，P0 2 个；
  - 正确识别 `paySuccess`、`cancelOrder` 两个 Controller 入口；
  - 正确识别 `pms_sku_stock` 表和 `lockStockBySkuId`、`reduceSkuStock`、`releaseStockBySkuId` 三个 Mapper 方法。

## 下一步

- 用 JavaParser 建立方法级调用关系；
- 增加 MyBatis Mapper/XML 与 DDL 变更用例；
- 用 2～3 个内部真实变更做二次校准，重点看 P0/P1 漏报。
