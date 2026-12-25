import java.time.DayOfWeek;
import java.time.LocalDate;
import java.util.EnumMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** The opening hours of one place. */
public class Hours {
    private final Map<DayOfWeek, List<Slot>> week = new EnumMap<>(DayOfWeek.class);
    private final Set<LocalDate> closed = new HashSet<>();

    /** Several slots on one day: closed in between, for lunch. */
    public Hours on(DayOfWeek day, Slot... slots) {
        week.put(day, List.of(slots));
        return this;
    }

    /** A holiday: the door is not opened on this date. */
    public Hours closedOn(LocalDate date) {
        closed.add(date);
        return this;
    }

    /** The slots that start on this date. */
    public List<Slot> startingOn(LocalDate date) {
        return closed.contains(date) ? List.of() : week.getOrDefault(date.getDayOfWeek(), List.of());
    }
}
