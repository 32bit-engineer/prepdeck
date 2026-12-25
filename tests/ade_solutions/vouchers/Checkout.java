import java.time.LocalDate;
import java.util.List;
import java.util.Locale;

public class Checkout {
    private final VoucherBook book;

    public Checkout(VoucherBook book) {
        this.book = book;
    }

    public long total(List<Item> cart) {
        return cart.stream().mapToLong(Item::cents).sum();
    }

    public long discount(String typed, String customerId, List<Item> cart, LocalDate today) {
        Voucher voucher = book.find(typed.trim().toUpperCase(Locale.ROOT));
        if (voucher == null) throw new VoucherException("We do not know this code.");
        if (today.isAfter(voucher.lastDay())) throw new VoucherException("This voucher has expired.");
        if (book.usedBy(customerId, voucher.code())) throw new VoucherException("You have already used this voucher.");
        if (total(cart) < voucher.minimumCents()) throw new VoucherException("Your cart is too small for this voucher.");
        long base = cart.stream().filter(item -> !item.giftCard()).mapToLong(Item::cents).sum();
        return Math.min(base, voucher.percent() > 0 ? base * voucher.percent() / 100 : voucher.cents());
    }
}
