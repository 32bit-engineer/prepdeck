import java.util.ArrayList;
import java.util.List;

/** Amounts are in cents. */
public class Order {
    public enum Status { NEW, PAID, PARTLY_REFUNDED, REFUNDED }

    public final String id;
    public final long paidCents;
    public Status status;
    public final List<Refund> refunds = new ArrayList<>();

    public Order(String id, long paidCents, Status status) {
        this.id = id;
        this.paidCents = paidCents;
        this.status = status;
    }
}
