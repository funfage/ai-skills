@RestController
@RequestMapping("/api/transfer")
public class TransferController {
    @Autowired
    private TransferService transferService;

    @PostMapping("/do")
    public Result<TransferResp> doTransfer(@RequestBody TransferReq req) {
        return Result.ok(transferService.transfer(req));
    }
}
