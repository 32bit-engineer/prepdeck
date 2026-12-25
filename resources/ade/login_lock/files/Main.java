/** Press Run to check your work. These checks are a start, not the whole story: add your own. */
public class Main {
    static int passed = 0, total = 0;

    public static void main(String[] args) {
        check("the right password works", () -> expect(fresh().login("ann@shop.example", "secret") == LoginResult.OK));
        check("a wrong password does not", () -> expect(fresh().login("ann@shop.example", "guess") == LoginResult.WRONG));
        check("guessing is stopped", () -> {
            Login login = fresh();
            for (int i = 0; i < 100; i++) login.login("ann@shop.example", "guess" + i);
            expect(login.login("ann@shop.example", "guess") == LoginResult.LOCKED);
        });
        System.out.println(passed + "/" + total + " tests passed");
    }

    static Login fresh() {
        Accounts accounts = new Accounts();
        accounts.add("ann@shop.example", "secret");
        return new Login(accounts, new TestClock());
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
