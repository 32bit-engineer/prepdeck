import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

public class Main {
    static List<String> ran = new ArrayList<>();

    static Job job(String name, String... needs) { return new Job(name, List.of(needs), 1, () -> ran.add(name)); }

    /** Breaks the first `breaks` times it is started. */
    static Job flaky(String name, int tries, int breaks, String... needs) {
        int[] started = {0};
        return new Job(name, List.of(needs), tries, () -> { ran.add(name); if (++started[0] <= breaks) throw new Exception("no"); });
    }

    static Map<String, Result> night(Job... jobs) {
        ran.clear();
        return new Night().run(Arrays.asList(jobs));
    }

    static void refused(Job... jobs) {
        try { night(jobs); } catch (PlanException e) { expect(ran.isEmpty()); return; }
        throw new AssertionError();
    }

    static boolean before(String a, String b) { return ran.contains(a) && ran.indexOf(a) < ran.indexOf(b); }

    public static void main(String[] args) {
        check("waits", () -> {
            Map<String, Result> r = night(job("report", "numbers", "rates"), job("numbers", "import"), job("rates"), job("import"));
            expect(before("import", "numbers") && before("numbers", "report") && before("rates", "report") && r.size() == 4 && r.values().stream().allMatch(x -> x == Result.DONE));
        });
        check("file_order", () -> { night(job("d"), job("a"), job("c"), job("b")); expect(ran.equals(List.of("d", "a", "c", "b"))); });
        check("once", () -> { night(job("end", "left", "right"), job("left", "start"), job("right", "start"), job("start")); expect(ran.size() == 4 && ran.stream().distinct().count() == 4); });
        check("others_go_on", () -> {
            Map<String, Result> r = night(flaky("bad", 1, 9), job("good"), job("after", "good"));
            expect(r.get("bad") == Result.FAILED && r.get("good") == Result.DONE && r.get("after") == Result.DONE);
        });
        check("skipped", () -> {
            Map<String, Result> r = night(flaky("bad", 1, 9), job("next", "bad"), job("last", "next"), job("mixed", "good", "bad"), job("good"));
            expect(r.get("next") == Result.SKIPPED && r.get("last") == Result.SKIPPED && r.get("mixed") == Result.SKIPPED && r.get("good") == Result.DONE);
            expect(!ran.contains("next") && !ran.contains("last") && !ran.contains("mixed"));
        });
        check("tries", () -> {
            Map<String, Result> r = night(flaky("server", 3, 2), job("next", "server"));
            expect(r.get("server") == Result.DONE && r.get("next") == Result.DONE && ran.equals(List.of("server", "server", "server", "next")));
        });
        check("gives_up", () -> { Map<String, Result> r = night(flaky("server", 3, 99)); expect(r.get("server") == Result.FAILED && ran.size() == 3); });
        check("not_again", () -> { Map<String, Result> r = night(flaky("fine", 5, 0), flaky("bad", 1, 9)); expect(r.get("fine") == Result.DONE && ran.equals(List.of("fine", "bad"))); });
        check("circle", () -> { refused(job("ok"), job("a", "b"), job("b", "c"), job("c", "a")); refused(job("ok"), job("me", "me")); });
        check("unknown", () -> refused(job("ok"), job("report", "numbres")));
    }

    static void expect(boolean ok) { if (!ok) throw new AssertionError(); }

    static void check(String name, Runnable test) {
        String result = "PASS";
        try { test.run(); } catch (Throwable e) { result = "FAIL"; }
        System.out.println("\n@@ " + result + " " + name);
    }
}
