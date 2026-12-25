import java.time.Duration;

public class Settings {
    /** This many wrong passwords in a row shut an account. */
    public static final int MAX_WRONG = 5;
    /** How long it stays shut, counted from the wrong password that shut it. */
    public static final Duration SHUT_FOR = Duration.ofMinutes(15);
}
