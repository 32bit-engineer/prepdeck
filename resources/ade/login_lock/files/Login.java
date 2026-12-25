import java.time.Clock;

public class Login {
    private final Accounts accounts;
    private final Clock clock;

    public Login(Accounts accounts, Clock clock) {
        this.accounts = accounts;
        this.clock = clock;
    }

    public LoginResult login(String email, String password) {
        // TODO: nothing stops people who keep guessing
        return accounts.matches(email, password) ? LoginResult.OK : LoginResult.WRONG;
    }
}
