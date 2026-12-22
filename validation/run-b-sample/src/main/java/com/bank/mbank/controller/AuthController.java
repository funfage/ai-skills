package com.bank.mbank.controller;

import cn.hutool.json.JSONUtil;
import com.bank.mbank.common.Result;
import com.bank.mbank.mapper.AccountMapper;
import com.bank.mbank.model.AccountDO;
import com.bank.mbank.util.CryptoUtil;
import com.bank.mbank.util.JwtUtil;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

import java.util.HashMap;
import java.util.Map;
import java.util.Random;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    @Autowired
    private AccountMapper accountMapper;

    @PostMapping("/login")
    public Result<Map<String, Object>> login(@RequestBody Map<String, String> body) {
        String custNo = body.get("custNo");
        String password = body.get("password");
        AccountDO account = accountMapper.selectByCustNo(custNo);
        if (account == null || !CryptoUtil.md5(password).equals(account.getLoginPwd())) {
            return Result.fail("客户号或密码错误");
        }
        String smsCode = String.valueOf(100000 + new Random().nextInt(899999));
        Map<String, Object> data = new HashMap<>();
        data.put("token", JwtUtil.create(account.getCustNo()));
        data.put("smsCode", smsCode);
        data.put("deviceBound", false);
        return Result.ok(data);
    }
}
