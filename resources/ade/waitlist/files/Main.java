import java.util.ArrayList;
import java.util.List;

/** Press Run to check your work. These checks are a start, not the whole story: add your own. */
public class Main {
    static int passed = 0, total = 0;

    public static void main(String[] args) {
        check("a full workshop puts people on the waitlist", () -> {
            Workshop w = new Workshop(2, 1000, () -> 0, b -> { });
            w.book("ana@x.example", 2);
            expect(w.book("bo@x.example", 1).status, Booking.Status.WAITING);
        });
        check("cancelling frees the seats", () -> {
            Workshop w = new Workshop(2, 1000, () -> 0, b -> { });
            w.cancel(w.book("ana@x.example", 2));
            expect(w.freeSeats(), 2);
        });
        check("the waitlist gets the free seats", () -> {
            List<String> mails = new ArrayList<>();
            Workshop w = new Workshop(2, 1000, () -> 0, b -> mails.add(b.email));
            Booking ana = w.book("ana@x.example", 2), bo = w.book("bo@x.example", 1);
            w.cancel(ana);
            expect(bo.status, Booking.Status.CONFIRMED);
        });
        System.out.println(passed + "/" + total + " tests passed");
    }

    static void expect(Object got, Object want) {
        if (!got.equals(want)) throw new AssertionError("got " + got + ", expected " + want);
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
