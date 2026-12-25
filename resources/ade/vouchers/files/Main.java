import java.time.LocalDate;
import java.util.List;

/** Press Run to check your work. These checks are a start, not the whole story: add your own. */
public class Main {
    static int passed = 0, total = 0;

    public static void main(String[] args) {
        LocalDate today = LocalDate.parse("2025-03-03");
        List<Item> cart = List.of(new Item("Chair", 2000, 2, false));
        VoucherBook book = new VoucherBook();
        book.add(new Voucher("SPRING10", 10, 0, 0, LocalDate.parse("2025-03-31")));
        Checkout checkout = new Checkout(book);
        check("the cart is added up", () -> expect(checkout.total(cart) == 4000));
        check("ten percent off", () -> expect(checkout.discount("SPRING10", "ann", cart, today) == 400));
        check("a code that does not exist is refused", () -> {
            try {
                checkout.discount("NOPE", "ann", cart, today);
            } catch (VoucherException e) {
                return;
            }
            throw new AssertionError("it was accepted");
        });
        System.out.println(passed + "/" + total + " tests passed");
    }

    static void expect(boolean ok) {
        if (!ok) throw new AssertionError("not what was expected");
    }

    static void check(String name, Runnable test) {
        total++;
        try {
            test.run();
            passed++;
            System.out.println("PASS  " + name);
        } catch (Throwable e) {
            System.out.println("FAIL  " + name + ": " + e.getMessage());
        }
    }
}
