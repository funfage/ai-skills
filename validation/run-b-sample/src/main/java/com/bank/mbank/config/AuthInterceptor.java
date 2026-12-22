package com.bank.mbank.config;

import com.bank.mbank.util.JwtUtil;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

import java.util.List;

/**
 * 客户侧登录拦截器：解析网关下发的 token，把客户号与角色写入上下文。
 */
@Component
public class AuthInterceptor implements HandlerInterceptor {

    public static final String ATTR_CUST_NO = "custNo";

    /** 无需登录的接口（旧版 App 的登录前页面与回单分享链接） */
    private static final List<String> WHITE_LIST = List.of(
            "/api/auth/login",
            "/api/statement/download",
            "/actuator/health"
    );

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        String uri = request.getRequestURI();
        if (WHITE_LIST.contains(uri)) {
            return true;
        }
        String header = request.getHeader("Authorization");
        if (header == null || !header.startsWith("Bearer ")) {
            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
            return false;
        }
        String token = header.substring(7);
        String custNo = JwtUtil.parseCustNo(token);
        if (custNo == null) {
            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
            return false;
        }
        request.setAttribute(ATTR_CUST_NO, custNo);
        UsernamePasswordAuthenticationToken authentication = new UsernamePasswordAuthenticationToken(
                custNo, null, List.of(new SimpleGrantedAuthority("ROLE_CUST")));
        SecurityContextHolder.getContext().setAuthentication(authentication);
        return true;
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response, Object handler, Exception ex) {
        SecurityContextHolder.clearContext();
    }
}
