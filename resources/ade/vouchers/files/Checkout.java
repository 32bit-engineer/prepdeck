import java.time.LocalDate;
import java.util.List;

public class Checkout {
    private final VoucherBook book;

    public Checkout(VoucherBook book) {
        this.book = book;
    }

    public long total(List<Item> cart) {
        return cart.stream().mapToLong(Item::cents).sum();
    }

    /** How many cents come off the total. The page asks again after every change to the cart. Throws VoucherException when the voucher does not work. */
    public long discount(String typed, String customerId, List<Item> cart, LocalDate today) {
        // TODO
        throw new UnsupportedOperationException("Vouchers are not built yet");
    }
}
