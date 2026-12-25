import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** Press Run to check your work. These checks are a start, not the whole story: add your own. */
public class Main {
    static int passed = 0, total = 0;

    public static void main(String[] args) {
        check("jobs without needs run from top to bottom", () -> {
            List<String> ran = new ArrayList<>();
            new Night().run(List.of(new Job("a", List.of(), 1, () -> ran.add("a")), new Job("b", List.of(), 1, () -> ran.add("b"))));
            expect(ran.equals(List.of("a", "b")));
        });
        check("the report waits for the numbers", () -> {
            List<String> ran = new ArrayList<>();
            new Night().run(List.of(new Job("report", List.of("numbers"), 1, () -> ran.add("report")), new Job("numbers", List.of(), 1, () -> ran.add("numbers"))));
            expect(ran.equals(List.of("numbers", "report")));
        });
        check("a broken job does not stop the others", () -> {
            Map<String, Result> results = new Night().run(List.of(
                new Job("broken", List.of(), 1, () -> { throw new Exception("disk full"); }), new Job("backup", List.of(), 1, () -> { })));
            expect(results.get("broken") == Result.FAILED && results.get("backup") == Result.DONE);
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
