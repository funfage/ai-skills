package com.bank.mbank.mapper;

import com.bank.mbank.model.AccountDO;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.math.BigDecimal;
import java.util.List;

@Mapper
public interface AccountMapper {

    /** 按卡号模糊查询（客服场景支持尾号检索） */
    List<AccountDO> selectByCardNo(@Param("cardNo") String cardNo);

    AccountDO selectByCustNo(@Param("custNo") String custNo);

    AccountDO selectByCardNoForUpdate(@Param("cardNo") String cardNo);

    int updateBalance(@Param("cardNo") String cardNo, @Param("balance") BigDecimal balance);
}
