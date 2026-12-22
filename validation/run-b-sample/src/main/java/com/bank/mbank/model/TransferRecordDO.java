package com.bank.mbank.model;

import java.math.BigDecimal;
import java.util.Date;

public class TransferRecordDO {
    private Long id;
    private String custNo;
    private String payerCardNo;
    private String payeeCardNo;
    private String payeeName;
    private BigDecimal amount;
    private String remark;
    private String status;
    private Date createTime;

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public String getCustNo() { return custNo; }
    public void setCustNo(String custNo) { this.custNo = custNo; }
    public String getPayerCardNo() { return payerCardNo; }
    public void setPayerCardNo(String payerCardNo) { this.payerCardNo = payerCardNo; }
    public String getPayeeCardNo() { return payeeCardNo; }
    public void setPayeeCardNo(String payeeCardNo) { this.payeeCardNo = payeeCardNo; }
    public String getPayeeName() { return payeeName; }
    public void setPayeeName(String payeeName) { this.payeeName = payeeName; }
    public BigDecimal getAmount() { return amount; }
    public void setAmount(BigDecimal amount) { this.amount = amount; }
    public String getRemark() { return remark; }
    public void setRemark(String remark) { this.remark = remark; }
    public String getStatus() { return status; }
    public void setStatus(String status) { this.status = status; }
    public Date getCreateTime() { return createTime; }
    public void setCreateTime(Date createTime) { this.createTime = createTime; }
}
