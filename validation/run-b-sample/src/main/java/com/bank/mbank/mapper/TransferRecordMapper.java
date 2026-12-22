package com.bank.mbank.mapper;

import com.bank.mbank.model.TransferRecordDO;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.math.BigDecimal;
import java.util.List;

@Mapper
public interface TransferRecordMapper {

    int insert(TransferRecordDO record);

    List<TransferRecordDO> selectByCardNo(@Param("cardNo") String cardNo, @Param("sortField") String sortField);

    BigDecimal sumToday(@Param("cardNo") String cardNo);
}
