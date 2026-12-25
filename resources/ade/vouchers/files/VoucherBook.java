import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/** All vouchers, and who has used which. Codes are kept in capitals. */
public class VoucherBook {
    private final Map<String, Voucher> byCode = new HashMap<>();
    private final Set<String> used = new HashSet<>();

    public void add(Voucher voucher) { byCode.put(voucher.code(), voucher); }

    /** null when there is no such voucher. */
    public Voucher find(String code) { return byCode.get(code); }

    /** One voucher works once for each customer. */
    public boolean usedBy(String customerId, String code) { return used.contains(customerId + " " + code); }

    /** The order service calls this when the order is paid. */
    public void markUsed(String customerId, String code) { used.add(customerId + " " + code); }
}
