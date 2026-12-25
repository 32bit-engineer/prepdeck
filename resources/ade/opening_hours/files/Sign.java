import java.time.LocalDateTime;

/** The sign on the website. */
public class Sign {
    private final Hours hours;

    public Sign(Hours hours) {
        this.hours = hours;
    }

    /** now is the local time of the shop. */
    public boolean isOpen(LocalDateTime now) {
        // TODO
        throw new UnsupportedOperationException("The sign is not built yet");
    }
}
