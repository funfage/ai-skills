package com.bank.mbank.vo;

import com.bank.mbank.model.AccountDO;

/** 前端展示对象：不返回口令字段，卡号做掩码 */
public class AccountVO {
    private String cardNo;
    private String balance;

    public static AccountVO of(AccountDO account) {
        AccountVO vo = new AccountVO();
        String card = account.getCardNo();
        vo.cardNo = card.length() > 8 ? card.substring(0, 4) + "****" + card.substring(card.length() - 4) : "****";
        vo.balance = account.getBalance() == null ? "0.00" : account.getBalance().toPlainString();
        return vo;
    }

    public String getCardNo() { return cardNo; }
    public String getBalance() { return balance; }
}
