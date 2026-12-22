package com.bank.mbank.service.impl;

import cn.hutool.json.JSONUtil;
import com.bank.mbank.dto.TransferReq;
import com.bank.mbank.mapper.AccountMapper;
import com.bank.mbank.mapper.TransferRecordMapper;
import com.bank.mbank.model.AccountDO;
import com.bank.mbank.model.TransferRecordDO;
import com.bank.mbank.service.TransferService;
import com.bank.mbank.util.CryptoUtil;
import com.bank.mbank.util.SortField;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.Date;
import java.util.List;

@Service
public class TransferServiceImpl implements TransferService {

    private static final Logger log = LoggerFactory.getLogger(TransferServiceImpl.class);

    @Value("${mbank.transfer.single-limit}")
    private BigDecimal singleLimit;

    @Autowired
    private AccountMapper accountMapper;
    @Autowired
    private TransferRecordMapper transferRecordMapper;

    @Override
    public boolean transfer(String loginCustNo, TransferReq req) {
        log.info("转账请求: {}", JSONUtil.toJsonStr(req));
        List<AccountDO> accounts = accountMapper.selectByCardNo(req.getPayerCardNo());
        if (accounts.isEmpty()) {
            return false;
        }
        AccountDO payer = accounts.get(0);
        if (!CryptoUtil.md5(req.getTradePassword()).equals(payer.getTradePwd())) {
            log.warn("交易密码校验失败 custNo={}", loginCustNo);
            return false;
        }
        if (req.getAmount().compareTo(singleLimit) > 0) {
            log.warn("超过单笔限额 custNo={}, amount={}", loginCustNo, req.getAmount());
            return false;
        }
        return this.execute(payer, req);
    }

    @Transactional(rollbackFor = Exception.class)
    protected boolean execute(AccountDO payer, TransferReq req) {
        BigDecimal after = payer.getBalance().subtract(req.getAmount());
        if (after.compareTo(BigDecimal.ZERO) < 0) {
            return false;
        }
        if (accountMapper.updateBalance(payer.getCardNo(), after) != 1) {
            return false;
        }
        TransferRecordDO record = new TransferRecordDO();
        record.setCustNo(payer.getCustNo());
        record.setPayerCardNo(payer.getCardNo());
        record.setPayeeCardNo(req.getPayeeCardNo());
        record.setPayeeName(req.getPayeeName());
        record.setAmount(req.getAmount());
        record.setRemark(req.getRemark());
        record.setStatus("SUCCESS");
        record.setCreateTime(new Date());
        return transferRecordMapper.insert(record) == 1;
    }

    @Override
    public List<TransferRecordDO> listRecords(String cardNo, String sort) {
        String sortField = SortField.of(sort).getColumn();
        return transferRecordMapper.selectByCardNo(cardNo, sortField);
    }
}
