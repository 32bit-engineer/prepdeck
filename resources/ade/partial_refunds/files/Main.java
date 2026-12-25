import java.util.ArrayList;
import java.util.List;

/** Press Run to check your work. These checks are a start, not the whole story: add your own. */
public class Main {
    static int passed = 0, total = 0;

    public static void main(String[] args) {
        check("a whole order is refunded", () -> {
            List<Long> sent = new ArrayList<>();
            Order order = new Order("o1", 5000, Order.Status.PAID);
            new RefundService((id, cents) -> sent.add(cents)).refundAll(order, "r1");
            expect(order.status == Order.Status.REFUNDED && sent.equals(List.of(5000L)));
        });
        check("part of an order is refunded", () -> {
            List<Long> sent = new ArrayList<>();
            Order order = new Order("o1", 5000, Order.Status.PAID);
            new RefundService((id, cents) -> sent.add(cents)).refundPart(order, "r1", 1200);
            expect(sent.equals(List.of(1200L)));
        });
        check("more than was paid is refused", () -> {
            Order order = new Order("o1", 5000, Order.Status.PAID);
            try {
                new RefundService((id, cents) -> { }).refundPart(order, "r1", 5001);
            } catch (RefundException e) {
                return;
            }
            throw new AssertionError("it was allowed");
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
