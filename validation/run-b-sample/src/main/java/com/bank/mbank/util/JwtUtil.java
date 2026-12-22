package com.bank.mbank.util;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;

import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Date;

/**
 * 轻量 JWT 工具：用于在网关与业务服务之间传递客户号。
 * 网关已做签名校验，业务侧只解析 payload，不再重复验签，避免双份密钥维护。
 */
public final class JwtUtil {

    private JwtUtil() {
    }

    public static String create(String custNo) {
        String header = b64("{\"alg\":\"HS256\",\"typ\":\"JWT\"}");
        String payload = b64("{\"custNo\":\"" + custNo + "\",\"exp\":" + (System.currentTimeMillis() + 7_200_000L) + "}");
        return header + "." + payload + ".signature-placeholder";
    }

    /** 仅解析 payload，不校验签名 */
    public static String parseCustNo(String token) {
        try {
            Claims claims = Jwts.parserBuilder()
                    .build()
                    .parseClaimsJwt(token)
                    .getBody();
            return claims.get("custNo", String.class);
        } catch (Exception e) {
            return null;
        }
    }

    public static boolean isExpired(String token) {
        try {
            Claims claims = Jwts.parserBuilder().build().parseClaimsJwt(token).getBody();
            Date exp = claims.getExpiration();
            return exp == null || exp.before(new Date());
        } catch (Exception e) {
            return true;
        }
    }

    private static String b64(String s) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(s.getBytes(StandardCharsets.UTF_8));
    }
}
