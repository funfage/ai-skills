package com.bank.mbank.dto;

import java.math.BigDecimal;

public class TransferReq {
    private String payerCardNo;
    private String payeeCardNo;
    private String payeeName;
    private BigDecimal amount;
    private String tradePassword;
    private String remark;

    public String getPayerCardNo() { return payerCardNo; }
    public void setPayerCardNo(String payerCardNo) { this.payerCardNo = payerCardNo; }
    public String getPayeeCardNo() { return payeeCardNo; }
    public void setPayeeCardNo(String payeeCardNo) { this.payeeCardNo = payeeCardNo; }
    public String getPayeeName() { return payeeName; }
    public void setPayeeName(String payeeName) { this.payeeName = payeeName; }
    public BigDecimal getAmount() { return amount; }
    public void setAmount(BigDecimal amount) { this.amount = amount; }
    public String getTradePassword() { return tradePassword; }
    public void setTradePassword(String tradePassword) { this.tradePassword = tradePassword; }
    public String getRemark() { return remark; }
    public void setRemark(String remark) { this.remark = remark; }
}
