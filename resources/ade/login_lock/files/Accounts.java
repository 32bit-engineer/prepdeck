import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

/** Stands in for the user database. */
public class Accounts {
    private final Map<String, String> passwords = new HashMap<>();

    public void add(String email, String password) { passwords.put(key(email), password); }

    /** False for a wrong password, and for an email that nobody has. */
    public boolean matches(String email, String password) { return password.equals(passwords.get(key(email))); }

    /** Ann@Shop.example and ann@shop.example are one account. */
    public static String key(String email) { return email.trim().toLowerCase(Locale.ROOT); }
}
