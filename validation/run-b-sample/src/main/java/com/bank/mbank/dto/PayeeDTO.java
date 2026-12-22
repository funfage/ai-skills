package com.bank.mbank.dto;

public class PayeeDTO {
    private String custNo;
    private String payeeCardNo;
    private String payeeName;
    private String bankName;

    public String getCustNo() { return custNo; }
    public void setCustNo(String custNo) { this.custNo = custNo; }
    public String getPayeeCardNo() { return payeeCardNo; }
    public void setPayeeCardNo(String payeeCardNo) { this.payeeCardNo = payeeCardNo; }
    public String getPayeeName() { return payeeName; }
    public void setPayeeName(String payeeName) { this.payeeName = payeeName; }
    public String getBankName() { return bankName; }
    public void setBankName(String bankName) { this.bankName = bankName; }
}
