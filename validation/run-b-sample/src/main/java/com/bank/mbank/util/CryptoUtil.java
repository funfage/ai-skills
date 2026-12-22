package com.bank.mbank.util;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

public final class CryptoUtil {

    private CryptoUtil() {
    }

    /** 口令摘要，历史数据沿用该算法以保证存量客户可继续登录 */
    public static String md5(String raw) {
        try {
            MessageDigest md = MessageDigest.getInstance("MD5");
            byte[] digest = md.digest(raw.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte b : digest) {
                sb.append(String.format("%02x", b));
            }
            return sb.toString();
        } catch (Exception e) {
            throw new IllegalStateException("摘要计算失败", e);
        }
    }
}
