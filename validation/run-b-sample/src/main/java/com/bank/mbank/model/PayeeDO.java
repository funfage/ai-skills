package com.bank.mbank.model;

public class PayeeDO {
    private Long id;
    private String custNo;
    private String payeeCardNo;
    private String payeeName;
    private String bankName;

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public String getCustNo() { return custNo; }
    public void setCustNo(String custNo) { this.custNo = custNo; }
    public String getPayeeCardNo() { return payeeCardNo; }
    public void setPayeeCardNo(String payeeCardNo) { this.payeeCardNo = payeeCardNo; }
    public String getPayeeName() { return payeeName; }
    public void setPayeeName(String payeeName) { this.payeeName = payeeName; }
    public String getBankName() { return bankName; }
    public void setBankName(String bankName) { this.bankName = bankName; }
}
