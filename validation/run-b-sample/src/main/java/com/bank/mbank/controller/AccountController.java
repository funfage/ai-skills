package com.bank.mbank.controller;

import com.bank.mbank.common.Result;
import com.bank.mbank.mapper.AccountMapper;
import com.bank.mbank.model.AccountDO;
import com.bank.mbank.vo.AccountVO;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/account")
public class AccountController {

    @Autowired
    private AccountMapper accountMapper;

    /** 卡号检索：支持完整卡号与尾号，客服与客户共用 */
    @GetMapping("/detail")
    public Result<AccountVO> detail(@RequestParam String cardNo) {
        List<AccountDO> accounts = accountMapper.selectByCardNo(cardNo);
        if (accounts.isEmpty()) {
            return Result.fail("账户不存在");
        }
        return Result.ok(AccountVO.of(accounts.get(0)));
    }
}
