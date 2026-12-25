import java.util.ArrayList;
import java.util.List;

public class Main {
    static List<Long> sent;
    static boolean down;

    static RefundService service() {
        sent = new ArrayList<>();
        down = false;
        return new RefundService((id, cents) -> {
            if (down) throw new PaymentGateway.GatewayException("no answer");
            sent.add(cents);
        });
    }

    static Order paid(long cents) { return new Order("o1", cents, Order.Status.PAID); }

    static long moved() { long sum = 0; for (long c : sent) sum += c; return sum; }

    static void refused(Runnable r) {
        try { r.run(); } catch (RefundException e) { return; }
        throw new AssertionError();
    }

    public static void main(String[] args) {
        check("partial", () -> {
            Order o = paid(5000);
            Refund r = service().refundPart(o, "a", 1200);
            expect(sent.equals(List.of(1200L)) && r.cents() == 1200 && o.refunds.size() == 1);
        });
        check("several", () -> {
            Order o = paid(5000);
            RefundService s = service();
            s.refundPart(o, "a", 1200);
            s.refundPart(o, "b", 800);
            expect(moved() == 2000 && o.refunds.size() == 2);
        });
        check("never_too_much", () -> {
            Order o = paid(5000);
            RefundService s = service();
            s.refundPart(o, "a", 3000);
            refused(() -> s.refundPart(o, "b", 2001));
            expect(moved() == 3000);
        });
        check("bad_amount", () -> {
            RefundService s = service();
            refused(() -> s.refundPart(paid(5000), "a", 0));
            refused(() -> s.refundPart(paid(5000), "b", -100));
            expect(sent.isEmpty());
        });
        check("same_request", () -> {
            Order o = paid(5000);
            RefundService s = service();
            Refund one = s.refundPart(o, "a", 1200), two = s.refundPart(o, "a", 1200);
            expect(moved() == 1200 && one.equals(two) && o.refunds.size() == 1);
        });
        check("status", () -> {
            Order o = paid(5000);
            RefundService s = service();
            s.refundPart(o, "a", 4000);
            expect(o.status == Order.Status.PARTLY_REFUNDED);
            s.refundPart(o, "b", 1000);
            expect(o.status == Order.Status.REFUNDED);
        });
        check("unpaid", () -> {
            RefundService s = service();
            refused(() -> s.refundPart(new Order("o1", 5000, Order.Status.NEW), "a", 100));
            expect(sent.isEmpty());
        });
        check("gateway_fails", () -> {
            Order o = paid(5000);
            RefundService s = service();
            down = true;
            try { s.refundPart(o, "a", 1000); } catch (PaymentGateway.GatewayException | RefundException e) { }
            expect(o.refunds.isEmpty() && o.status == Order.Status.PAID);
            down = false;
            s.refundPart(o, "a", 1000);
            expect(moved() == 1000);
        });
        check("full_after_part", () -> {
            Order o = paid(5000);
            RefundService s = service();
            s.refundPart(o, "a", 1200);
            s.refundAll(o, "b");
            expect(moved() == 5000 && o.status == Order.Status.REFUNDED);
        });
    }

    static void expect(boolean ok) { if (!ok) throw new AssertionError(); }

    static void check(String name, Runnable test) {
        String result = "PASS";
        try { test.run(); } catch (Throwable e) { result = "FAIL"; }
        System.out.println("\n@@ " + result + " " + name);
    }
}
