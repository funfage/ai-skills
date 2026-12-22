package com.bank.mbank.controller;

import com.bank.mbank.common.Result;
import com.bank.mbank.config.AuthInterceptor;
import com.bank.mbank.dto.PayeeDTO;
import com.bank.mbank.mapper.PayeeMapper;
import com.bank.mbank.model.PayeeDO;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.BeanUtils;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/payee")
public class PayeeController {

    @Autowired
    private PayeeMapper payeeMapper;

    @PostMapping("/add")
    public Result<String> add(@RequestBody PayeeDTO dto) {
        PayeeDO payee = new PayeeDO();
        BeanUtils.copyProperties(dto, payee);
        return payeeMapper.insert(payee) == 1 ? Result.ok("ok") : Result.fail("新增失败");
    }

    @GetMapping("/list")
    public Result<List<PayeeDO>> list(HttpServletRequest request) {
        String custNo = (String) request.getAttribute(AuthInterceptor.ATTR_CUST_NO);
        return Result.ok(payeeMapper.selectByCustNo(custNo));
    }

    @PostMapping("/delete")
    public Result<String> delete(@RequestParam Long id) {
        return payeeMapper.deleteByPrimaryKey(id) == 1 ? Result.ok("ok") : Result.fail("删除失败");
    }
}
