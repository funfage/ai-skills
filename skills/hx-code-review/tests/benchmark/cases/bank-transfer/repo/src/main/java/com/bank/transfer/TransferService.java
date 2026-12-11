@Service
public class TransferService {
    @Autowired
    private AccountMapper accountMapper;

    @Transactional
    public TransferResp transfer(TransferReq req) {
        AccountDO payer = accountMapper.selectByCardNo(req.getPayerCardNo());
        if (payer == null) {
            throw new BizException("付款账户不存在");
        }
        if (!req.getPassword().equals(payer.getTransPwd())) {
            throw new BizException("交易密码错误");
        }
        if (payer.getBalance().compareTo(req.getAmount()) < 0) {
            throw new BizException("余额不足");
        }
        accountMapper.updateBalance(req.getPayerCardNo(),
                payer.getBalance().subtract(req.getAmount()));
        accountMapper.updateBalance(req.getPayeeCardNo(), req.getAmount());
        return new TransferResp(req.getPayerCardNo(), req.getPayeeCardNo(), req.getAmount());
    }
}
