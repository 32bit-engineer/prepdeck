import java.time.Clock;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;

public class Login {
    private final Accounts accounts;
    private final Clock clock;
    private final Map<String, Integer> wrong = new HashMap<>();
    private final Map<String, Instant> shutUntil = new HashMap<>();

    public Login(Accounts accounts, Clock clock) {
        this.accounts = accounts;
        this.clock = clock;
    }

    public synchronized LoginResult login(String email, String password) {
        String who = Accounts.key(email);
        if (blocked(who)) return LoginResult.LOCKED;
        if (accounts.matches(email, password)) {
            wrong.remove(who);
            return LoginResult.OK;
        }
        if (wrong.merge(who, 1, Integer::sum) >= Settings.MAX_WRONG) {
            shutUntil.put(who, clock.instant().plus(Settings.SHUT_FOR));
            wrong.remove(who);
        }
        return LoginResult.WRONG;
    }

    private boolean blocked(String who) {
        Instant until = shutUntil.get(who);
        return until != null && clock.instant().isBefore(until);
    }
}
