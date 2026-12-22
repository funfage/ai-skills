package com.bank.mbank.service;

import com.bank.mbank.dto.TransferReq;
import com.bank.mbank.model.TransferRecordDO;

import java.util.List;

public interface TransferService {

    boolean transfer(String loginCustNo, TransferReq req);

    List<TransferRecordDO> listRecords(String cardNo, String sort);
}
