package com.bank.mbank.model;

import java.math.BigDecimal;

public class AccountDO {
    private Long id;
    private String custNo;
    private String cardNo;
    private BigDecimal balance;
    private String loginPwd;
    private String tradePwd;
    private Integer status;

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public String getCustNo() { return custNo; }
    public void setCustNo(String custNo) { this.custNo = custNo; }
    public String getCardNo() { return cardNo; }
    public void setCardNo(String cardNo) { this.cardNo = cardNo; }
    public BigDecimal getBalance() { return balance; }
    public void setBalance(BigDecimal balance) { this.balance = balance; }
    public String getLoginPwd() { return loginPwd; }
    public void setLoginPwd(String loginPwd) { this.loginPwd = loginPwd; }
    public String getTradePwd() { return tradePwd; }
    public void setTradePwd(String tradePwd) { this.tradePwd = tradePwd; }
    public Integer getStatus() { return status; }
    public void setStatus(Integer status) { this.status = status; }
}
