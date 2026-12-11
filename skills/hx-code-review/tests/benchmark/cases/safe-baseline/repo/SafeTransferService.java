public class SafeTransferService {
    public boolean same(BigDecimal amount, BigDecimal other) {
        return amount.compareTo(other) == 0;
    }

    public BigDecimal split(BigDecimal amount, int n) {
        return amount.divide(new BigDecimal(n), 2, RoundingMode.HALF_UP);
    }

    public BigDecimal round(BigDecimal amount) {
        return amount.setScale(2, RoundingMode.HALF_UP);
    }

    public boolean isZero(long amount) {
        return amount == 0L;
    }

    public boolean isPaid(String status) {
        return status == "PAID";
    }
}
