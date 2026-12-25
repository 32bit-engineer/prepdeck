import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.LocalDateTime;

public class Main {
    static Hours week() {
        return new Hours().on(DayOfWeek.MONDAY, Slot.of("09:00", "12:00"), Slot.of("13:00", "18:00")).on(DayOfWeek.FRIDAY, Slot.of("18:00", "02:00")).on(DayOfWeek.SATURDAY, Slot.of("18:00", "23:00"));
    }

    static boolean open(Hours hours, String at) { return new Sign(hours).isOpen(LocalDateTime.parse(at)); }

    public static void main(String[] args) {
        check("in_hours", () -> expect(open(week(), "2025-03-03T10:00") && open(week(), "2025-03-03T17:59") && !open(week(), "2025-03-03T08:59") && !open(week(), "2025-03-03T20:00")));
        check("edges", () -> expect(open(week(), "2025-03-03T09:00") && !open(week(), "2025-03-03T18:00")));
        check("lunch", () -> expect(open(week(), "2025-03-03T11:00") && !open(week(), "2025-03-03T12:30") && open(week(), "2025-03-03T13:00")));
        check("day_off", () -> expect(!open(week(), "2025-03-04T10:00") && open(week(), "2025-03-10T10:00")));
        check("evening", () -> expect(open(week(), "2025-03-07T18:00") && open(week(), "2025-03-07T23:30") && !open(week(), "2025-03-07T17:00")));
        check("after_midnight", () -> expect(open(week(), "2025-03-08T00:00") && open(week(), "2025-03-08T01:00") && !open(week(), "2025-03-08T02:00")));
        check("right_night", () -> expect(!open(week(), "2025-03-07T01:00") && !open(week(), "2025-03-09T01:00") && open(week(), "2025-03-08T01:00")));
        check("holiday", () -> expect(!open(week().closedOn(LocalDate.parse("2025-03-03")), "2025-03-03T10:00") && open(week().closedOn(LocalDate.parse("2025-03-03")), "2025-03-10T10:00")));
        check("night_before_holiday", () -> {
            Hours h = week().closedOn(LocalDate.parse("2025-03-08"));
            expect(open(h, "2025-03-08T01:00") && !open(h, "2025-03-08T19:00"));
            expect(!open(week().closedOn(LocalDate.parse("2025-03-07")), "2025-03-08T01:00"));
        });
    }

    static void expect(boolean ok) { if (!ok) throw new AssertionError(); }

    static void check(String name, Runnable test) {
        String result = "PASS";
        try { test.run(); } catch (Throwable e) { result = "FAIL"; }
        System.out.println("\n@@ " + result + " " + name);
    }
}
