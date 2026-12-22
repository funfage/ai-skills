package com.bank.mbank.mapper;

import com.bank.mbank.model.PayeeDO;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.List;

@Mapper
public interface PayeeMapper {

    int insert(PayeeDO payee);

    List<PayeeDO> selectByCustNo(@Param("custNo") String custNo);

    int deleteByPrimaryKey(@Param("id") Long id);
}
