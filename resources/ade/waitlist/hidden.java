import java.util.ArrayList;
import java.util.List;

public class Main {
    static List<String> mails;
    static long now;

    static Workshop workshop(int capacity) {
        mails = new ArrayList<>();
        now = 0;
        return new Workshop(capacity, 1000, () -> now, b -> mails.add(b.email));
    }

    static boolean in(Booking b) { return b.status == Booking.Status.CONFIRMED; }

    public static void main(String[] args) {
        check("promotes_first", () -> {
            Workshop w = workshop(2);
            Booking a = w.book("a", 2), b = w.book("b", 2), c = w.book("c", 2);
            w.cancel(a);
            expect(in(b) && !in(c) && w.freeSeats() == 0);
        });
        check("notifies", () -> {
            Workshop w = workshop(2);
            Booking a = w.book("a", 2);
            w.book("b", 2);
            w.book("c", 2);
            w.cancel(a);
            expect(mails.equals(List.of("a", "b")));
        });
        check("several", () -> {
            Workshop w = workshop(4);
            Booking a = w.book("a", 4), b = w.book("b", 1), c = w.book("c", 2);
            w.cancel(a);
            expect(in(b) && in(c) && w.freeSeats() == 1);
        });
        check("never_overbooked", () -> {
            Workshop w = workshop(4);
            Booking a = w.book("a", 1), rest = w.book("r", 3), b = w.book("b", 2);
            w.cancel(a);
            expect(!in(b) && w.freeSeats() == 1);
            w.cancel(rest);
            expect(in(b) && w.freeSeats() == 2);
        });
        check("fair", () -> {
            Workshop w = workshop(4);
            Booking a = w.book("a", 1), rest = w.book("r", 3), big = w.book("big", 2), small = w.book("small", 1);
            w.cancel(a);
            expect(!in(small) && !in(big));
            w.cancel(rest);
            expect(in(big) && in(small));
        });
        check("past", () -> {
            Workshop w = workshop(2);
            Booking a = w.book("a", 1), b = w.book("b", 1), c = w.book("c", 1), d = w.book("d", 1);
            w.cancel(a);
            expect(in(c));
            now = 1001;
            w.cancel(b);
            expect(!in(d));
        });
        check("cancel_waiting", () -> {
            Workshop w = workshop(2);
            Booking a = w.book("a", 2), b = w.book("b", 2), c = w.book("c", 2);
            w.cancel(b);
            expect(w.freeSeats() == 0 && !in(c));
            w.cancel(a);
            expect(in(c) && !in(b));
        });
        check("cancel_twice", () -> {
            Workshop w = workshop(2);
            Booking a = w.book("a", 2), b = w.book("b", 2);
            w.cancel(a);
            w.cancel(a);
            expect(in(b) && w.freeSeats() == 0 && mails.size() == 2);
        });
    }

    static void expect(boolean ok) { if (!ok) throw new AssertionError(); }

    static void check(String name, Runnable test) {
        String result = "PASS";
        try { test.run(); } catch (Throwable e) { result = "FAIL"; }
        System.out.println("\n@@ " + result + " " + name);
    }
}
