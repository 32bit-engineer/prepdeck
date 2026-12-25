import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;

/** A clock that is moved by hand, for the checks. */
public class TestClock extends Clock {
    private Instant now = Instant.parse("2025-03-03T10:00:00Z");

    public void pass(Duration time) { now = now.plus(time); }

    @Override public Instant instant() { return now; }
    @Override public ZoneId getZone() { return ZoneOffset.UTC; }
    @Override public Clock withZone(ZoneId zone) { return this; }
}
