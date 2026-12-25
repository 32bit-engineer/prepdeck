import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.LocalDateTime;

/** Press Run to check your work. These checks are a start, not the whole story: add your own. */
public class Main {
    static int passed = 0, total = 0;

    public static void main(String[] args) {
        Hours shop = new Hours().on(DayOfWeek.MONDAY, Slot.of("09:00", "18:00"));
        Hours bar = new Hours().on(DayOfWeek.FRIDAY, Slot.of("18:00", "02:00"));
        check("the hours of a day are known", () ->
            expect(shop.startingOn(LocalDate.parse("2025-03-03")).size() == 1 && shop.startingOn(LocalDate.parse("2025-03-04")).isEmpty()));
        check("open on Monday at ten", () -> expect(new Sign(shop).isOpen(LocalDateTime.parse("2025-03-03T10:00"))));
        check("closed on Monday at eight in the evening", () -> expect(!new Sign(shop).isOpen(LocalDateTime.parse("2025-03-03T20:00"))));
        check("the bar is open on Friday at eleven at night", () -> expect(new Sign(bar).isOpen(LocalDateTime.parse("2025-03-07T23:00"))));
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
