import java.time.LocalTime;

/** One stretch of opening time. When it ends earlier than it starts, it runs into the next day. At `until` the door is locked. */
public record Slot(LocalTime from, LocalTime until) {
    public static Slot of(String from, String until) {
        return new Slot(LocalTime.parse(from), LocalTime.parse(until));
    }
}
