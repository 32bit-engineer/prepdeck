import java.time.Duration;

public class Main {
    static final String ANN = "ann@shop.example", BO = "bo@shop.example";
    static TestClock clock;

    static Login fresh() {
        Accounts accounts = new Accounts();
        accounts.add(ANN, "secret");
        accounts.add(BO, "hidden");
        clock = new TestClock();
        return new Login(accounts, clock);
    }

    static void wrong(Login login, String email, int times) {
        for (int i = 0; i < times; i++) login.login(email, "guess" + i);
    }

    static Login shut() {
        Login login = fresh();
        wrong(login, ANN, 10);
        expect(login.login(ANN, "guess") == LoginResult.LOCKED);
        return login;
    }

    public static void main(String[] args) {
        check("shuts", () -> {
            Login login = fresh();
            for (int i = 0; i < 4; i++) expect(login.login(ANN, "guess") == LoginResult.WRONG);
            login.login(ANN, "guess");
            expect(login.login(ANN, "guess") == LoginResult.LOCKED);
        });
        check("right_password_too", () -> expect(shut().login(ANN, "secret") == LoginResult.LOCKED));
        check("in_a_row", () -> {
            Login login = fresh();
            for (int round = 0; round < 3; round++) {
                wrong(login, ANN, 4);
                expect(login.login(ANN, "secret") == LoginResult.OK);
            }
            wrong(login, ANN, 10);
            expect(login.login(ANN, "guess") == LoginResult.LOCKED);
        });
        check("opens_again", () -> {
            Login login = shut();
            clock.pass(Duration.ofMinutes(14));
            expect(login.login(ANN, "guess") == LoginResult.LOCKED);
            clock.pass(Duration.ofSeconds(61));
            expect(login.login(ANN, "secret") == LoginResult.OK);
        });
        check("not_longer", () -> {
            Login login = shut();
            for (int i = 0; i < 14; i++) { clock.pass(Duration.ofMinutes(1)); wrong(login, ANN, 10); }
            clock.pass(Duration.ofSeconds(61));
            expect(login.login(ANN, "secret") == LoginResult.OK);
        });
        check("fresh_count", () -> {
            Login login = shut();
            clock.pass(Duration.ofMinutes(16));
            expect(login.login(ANN, "guess") == LoginResult.WRONG && login.login(ANN, "guess") == LoginResult.WRONG && login.login(ANN, "secret") == LoginResult.OK);
        });
        check("only_this_one", () -> {
            Login login = shut();
            expect(login.login(BO, "guess") == LoginResult.WRONG && login.login(BO, "hidden") == LoginResult.OK && login.login(ANN, "guess") == LoginResult.LOCKED);
        });
        check("same_account", () -> {
            Login login = fresh();
            wrong(login, ANN, 4);
            wrong(login, "Ann@Shop.example", 4);
            expect(login.login("ANN@shop.example", "guess") == LoginResult.LOCKED);
        });
        check("nobody", () -> {
            Login login = fresh();
            expect(login.login("nobody@x.example", "guess") == LoginResult.WRONG);
            wrong(login, "nobody@x.example", 9);
            expect(login.login("nobody@x.example", "guess") == LoginResult.LOCKED);
        });
    }

    static void expect(boolean ok) { if (!ok) throw new AssertionError(); }

    static void check(String name, Runnable test) {
        String result = "PASS";
        try { test.run(); } catch (Throwable e) { result = "FAIL"; }
        System.out.println("\n@@ " + result + " " + name);
    }
}
