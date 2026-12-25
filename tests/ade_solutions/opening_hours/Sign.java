import java.time.LocalDateTime;
import java.time.LocalTime;

public class Sign {
    private final Hours hours;

    public Sign(Hours hours) {
        this.hours = hours;
    }

    public boolean isOpen(LocalDateTime now) {
        LocalTime time = now.toLocalTime();
        for (Slot slot : hours.startingOn(now.toLocalDate())) {
            if (!time.isBefore(slot.from()) && (overnight(slot) || time.isBefore(slot.until()))) return true;
        }
        for (Slot slot : hours.startingOn(now.toLocalDate().minusDays(1))) {
            if (overnight(slot) && time.isBefore(slot.until())) return true;
        }
        return false;
    }

    private static boolean overnight(Slot slot) {
        return slot.until().isBefore(slot.from());
    }
}
