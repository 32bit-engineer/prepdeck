import java.time.LocalDate;
import java.util.List;

public class Main {
    static final LocalDate TODAY = LocalDate.parse("2025-03-03");
    static final Item CHAIR = new Item("Chair", 2000, 2, false), CARD = new Item("Gift card", 5000, 1, true);
    static VoucherBook book;

    static Checkout checkout() {
        book = new VoucherBook();
        book.add(new Voucher("SPRING10", 10, 0, 0, TODAY));
        book.add(new Voucher("FIVE", 0, 500, 0, TODAY.plusDays(9)));
        book.add(new Voucher("HUGE", 0, 100000, 0, TODAY.plusDays(9)));
        book.add(new Voucher("BIG", 0, 1000, 4000, TODAY.plusDays(9)));
        return new Checkout(book);
    }

    static long off(String code, Item... cart) { return checkout().discount(code, "ann", List.of(cart), TODAY); }

    static void refused(Runnable r) {
        try { r.run(); } catch (VoucherException e) { expect(e.getMessage() != null && !e.getMessage().isBlank()); return; }
        throw new AssertionError();
    }

    public static void main(String[] args) {
        check("percent", () -> expect(off("SPRING10", CHAIR) == 400));
        check("amount", () -> expect(off("FIVE", CHAIR) == 500));
        check("typed", () -> expect(off(" spring10 ", CHAIR) == 400 && off("Five", CHAIR) == 500));
        check("not_below_zero", () -> expect(off("HUGE", CHAIR) == 4000));
        check("last_day", () -> {
            expect(off("SPRING10", CHAIR) == 400);
            refused(() -> checkout().discount("SPRING10", "ann", List.of(CHAIR), TODAY.plusDays(1)));
        });
        check("minimum", () -> {
            expect(off("BIG", CHAIR) == 1000);
            refused(() -> off("BIG", new Item("Cup", 3999, 1, false)));
        });
        check("unknown", () -> { refused(() -> off("NOPE", CHAIR)); refused(() -> off("", CHAIR)); });
        check("used", () -> {
            Checkout c = checkout();
            book.markUsed("ann", "FIVE");
            refused(() -> c.discount("five", "ann", List.of(CHAIR), TODAY));
            expect(c.discount("five", "bo", List.of(CHAIR), TODAY) == 500);
        });
        check("asking_is_free", () -> {
            Checkout c = checkout();
            for (int i = 0; i < 3; i++) expect(c.discount("FIVE", "ann", List.of(CHAIR), TODAY) == 500);
            expect(!book.usedBy("ann", "FIVE"));
        });
        check("gift_card", () -> expect(off("SPRING10", CHAIR, CARD) == 400 && off("HUGE", CARD, CHAIR) == 4000));
    }

    static void expect(boolean ok) { if (!ok) throw new AssertionError(); }

    static void check(String name, Runnable test) {
        String result = "PASS";
        try { test.run(); } catch (Throwable e) { result = "FAIL"; }
        System.out.println("\n@@ " + result + " " + name);
    }
}
