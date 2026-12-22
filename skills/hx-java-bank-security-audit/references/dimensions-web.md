# 维度切片：Web 与外部输入面

> 本文件是 20 维度清单的切片之一（共 5 个切片）。先读 `dimensions-index.md` 选文件，再用 `Read(offset, limit)` 只读需要的那一个维度 —— **不要整文件读入上下文**。
> 跨文件引用用维度编号寻址，映射见 `dimensions-index.md` 末尾的维度→文件表。

**本切片覆盖**（行号为本文件内起始行）：

| 维度 | 标题 | 行号 |
|---|---|---|
| 维度 1 | 注入 | 20–100 |
| 维度 6 | 文件操作 | 102–119 |
| 维度 7 | 反序列化与组件解析 | 121–141 |
| 维度 8 | SSRF 与外呼 | 143–162 |
| 维度 13 | 接口协议安全 | 164–182 |

**切片适用说明**：注入、文件操作、反序列化、SSRF、接口协议。这五个维度的共同点是**危险点集中在外层边界**（Controller、上传入口、反序列化入口、外呼出口），可以按入口逐个过；但每一条结论仍必须回到 Service 层确认防护是否真的存在。

---

## 维度 1 · 注入

### 检索锚点
```
${          # MyBatis XML 中优先于 #{}
+ *Mapper    # Mapper 方法名拼接调用
createStatement / PreparedStatement 拼接
@Select / @Update / @Delete 注解内的字符串拼接
order by / orderBy + 变量
SpelExpressionParser / parseExpression
Ognl.getValue / MVEL / ScriptEngine / GroovyShell
Runtime.getRuntime().exec / ProcessBuilder
```

### 危险特征

**1.1 MyBatis `${}` 拼接**（手机银行最高频、最致命）
```xml
<!-- 危险：${} 直接文本替换，等价拼字符串 -->
<select id="queryByCondition" resultType="Account">
  SELECT * FROM t_account WHERE cust_no = '${custNo}'
</select>

<!-- 危险：ORDER BY / 表名 / 列名用 ${} 且未做白名单 -->
<select id="queryList" resultType="Order">
  SELECT * FROM t_order ORDER BY ${sortField} ${sortOrder}
</select>
```
判定：`${}` 位于 WHERE 值位置，**且能给出调用链证明该值来自外部入参**、中间无强类型/白名单阻断 → 确认；给不出链路的一律降为疑似，并在缺陷里写明缺哪一段调用链。`${}` 用于排序字段/动态表名且无枚举白名单时，同样需要链路证明才能定确认 —— 只看写法不看可达性，就是规则集判断，不是代码审计。

**1.2 动态 SQL 标签内拼接**
```xml
<!-- 危险：<foreach> 的 ${} 与 choose 分支内拼接 -->
AND id IN (${ids})
AND ${column} = #{value}
```
`<if test="...">` 中用 OGNL 表达式本身也有注入面（判断语句内方法调用），配合 `${}` 一起看。

**1.3 Annotation SQL**
```java
@Select("SELECT * FROM t_user WHERE name = '" + name + "'")
```
只支持 `${}` 语义，存在拼接即确认。

**1.4 JPA / Hibernate**
```java
em.createQuery("from User where name = '" + name + "'");  // 确认
em.createNativeQuery(sql + " order by " + col);           // 确认
```

**1.5 SpEL 注入**
```java
SpelExpressionParser parser = new SpelExpressionParser();
parser.parseExpression(userInput).getValue();   // 可 RCE
@Value("#{" + input + "}")                       // 同上
```
SpEL/OGNL 的注入等价于远程代码执行，一律按**严重**起评。

**1.6 命令注入**
```java
Runtime.getRuntime().exec("sh -c " + cmd);
new ProcessBuilder("/bin/sh", "-c", userCmd);
```
参数中含外部输入即确认。注意 `exec(String)` 内部走空格分词的坑，与安全无关但影响利用判定。

**1.7 日志注入 / CRLF 注入**
外部输入拼进日志或 HTTP Header 未过滤 `\r\n`，可伪造日志行、分割响应。

### 易漏点
- Mapper XML 不在常规扫描路径（`src/main/resources/mapper/**`），容易整目录漏掉。
- `${}` 藏在公共 `<sql>` 片段里，被几十个 statement 引用，单点修复要全局改。
- MyBatis-Plus 的 `apply()`、`last()`、`orderByAsc(String)` 接收字符串时等价 `${}`，很多团队不知道这个坑。

```java
// 危险：MyBatis-Plus 动态拼接
queryWrapper.apply("date_format(create_time,'%Y') = " + year);
queryWrapper.last("limit " + pageSize);
queryWrapper.orderByAsc(request.getSortField());   // 列名注入
```

---

## 维度 6 · 文件操作

### 检索锚点
```
MultipartFile / transferTo / FileOutputStream / Files.copy / Files.newInputStream
getOriginalFilename / getContentType / getSize
ZipInputStream / ZipFile / TarArchive
Paths.get / new File( + 变量
```

### 检查项
- **上传**：是否校验扩展名（白名单而非黑名单）、是否校验 Content-Type、是否校验文件头魔数、是否校验大小、是否重命名存储、是否存储在 Web 可访问目录（可执行脚本 → RCE）。
- **路径穿越**：`new File(baseDir, fileName)` 中 `fileName` 含 `../` 是否被拦截；`Paths.get(base, name).normalize()` 后是否校验仍在 base 内。下载接口按名字取文件尤其危险。
- **Zip 解压炸弹**：解压前是否限制总大小与文件数（`ZipEntry.getSize()` 可为伪造值，需边解压边计数）。
- **临时文件**：是否用 `File.createTempFile`（安全）还是固定路径（可预测 → 竞态/覆盖）；是否 finally 删除。
- **文件上传后的访问权限**：上传的身份证照片、账单文件是否可通过 URL 直接访问（无鉴权）→ 高危。

---

## 维度 7 · 反序列化与组件解析

### 检索锚点
```
ObjectInputStream / readObject / readUnshared
JSON.parse / JSON.parseObject / JSONObject.parseObject   (fastjson)
@type / autoType / ParserConfig / setAutoTypeSupport
XStream / fromXML / ObjectMapper.enableDefaultTyping
Yaml.load / new Yaml()
Hessian / Dubbo 序列化 / Kryo / FST
```

### 检查项
- **Fastjson**：版本 < 1.2.83 且未开 safeMode → 高危；`JSON.parse(userInput)` 且对外暴露 → 严重（有公开利用链）。`JSON.parseObject(str)` 指定目标类只是缓解，仍需 safeMode。
- **Jackson**：`enableDefaultTyping()` / `activateDefaultTyping` → 高危。
- **XStream**：未设置 `allowTypes`/白名单 → 高危；版本 < 1.4.20 → 高危（版本清单见维度 15，两处口径一致）。
- **SnakeYAML**：`new Yaml()` 默认 `Constructor` 可实例化任意类，应使用 `SafeConstructor`。
- **原生反序列化**：`ObjectInputStream` 读取外部可控数据（含 Redis 缓存反序列化、RPC 报文）→ 严重。
- **Redis**：是否开启 `Jackson2JsonRedisSerializer` 而非 `JdkSerializationRedisSerializer`；Redis 未设密码且可从内网访问时，缓存投毒可致 RCE。

---

## 维度 8 · SSRF 与外呼

### 检索锚点
```
new URL( / HttpURLConnection / RestTemplate / WebClient / OkHttp / HttpClient
getForObject( / postForObject( / exchange(
setConnectTimeout / setReadTimeout
```

### 检查项
- 请求 URL 是否来自用户输入（图片抓取、回调通知、webhook、URL 预览）→ 需白名单域名。
- 是否只校验域名前缀（`startsWith("https://bank.com")` 可被 `https://bank.com.evil.com` 绕过）。
- 是否禁止内网地址（127.0.0.1、10/8、172.16/12、192.168/16、169.254、IPv6 回环）；是否校验解析后的真实 IP（防 DNS 重绑定）。
- 是否允许 `file://`、`gopher://`、`dict://` 等协议。
- 是否跟随重定向到内网。

### 附带检查
缺少超时的外呼会造成线程池耗尽（可用性问题，也常被当作拒绝服务风险记录）。

---

## 维度 13 · 接口协议安全

### 检查项
- **参数校验**：`@Valid` 是否真的加在 `@RequestBody` 前、`@Validated` 是否在类上、`BindingResult` 是否被忽略（有 `BindingResult` 参数时不抛异常）。校验注解是否覆盖所有关键字段（金额、卡号、手机号、枚举）。
- **批量赋值（Mass Assignment）**：直接用实体/DTO 接收请求体，导致 `custNo`、`balance`、`status` 等敏感字段可被覆盖。
```java
@PostMapping("/update")
public Result<?> update(@RequestBody Account account) {   // 前端可传 balance
    accountService.updateById(account);
}
```
- **重放攻击**：是否有 `timestamp + nonce + sign`，nonce 是否在 Redis 去重且 TTL 合理，timestamp 窗口是否 ≤5 分钟。
- **签名**：签名算法是否含全部关键字段、是否服务端重算、签名密钥是否前端可获取（写在 App 里即视为公开 → 必须配合设备/会话维度）。
- **限流防刷**：登录、短信发送、验证码校验、查询类接口是否有频控（IP + 用户 + 设备三维）。短信接口无限流 = 短信轰炸 + 资金损失。
- **响应过度暴露**：VO 是否用 `select *` 查全字段并直接返回（含 `password`、`salt`、内部状态字段）。检查实体直接作为响应体的情况。
- **Content-Type 与跨域**、HTTP 方法语义（GET 做写操作可被 CSRF/预取触发）。
- **幂等与去重**的接口层约定是否统一。

---
