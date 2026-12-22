package com.bank.mbank.controller;

import com.bank.mbank.common.Result;
import com.bank.mbank.dto.TransferReq;
import com.bank.mbank.model.TransferRecordDO;
import com.bank.mbank.service.TransferService;
import com.bank.mbank.config.AuthInterceptor;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/transfer")
public class TransferController {

    @Autowired
    private TransferService transferService;

    @PostMapping("/do")
    @PreAuthorize("hasRole('CUST')")
    public Result<String> doTransfer(@RequestBody TransferReq req, HttpServletRequest request) {
        String custNo = (String) request.getAttribute(AuthInterceptor.ATTR_CUST_NO);
        boolean ok = transferService.transfer(custNo, req);
        return ok ? Result.ok("受理成功") : Result.fail("转账失败");
    }

    @GetMapping("/records")
    public Result<List<TransferRecordDO>> records(@RequestParam String cardNo,
                                                  @RequestParam(defaultValue = "") String sort) {
        return Result.ok(transferService.listRecords(cardNo, sort));
    }
}
