/** The list of jobs makes no sense. Somebody has to fix it by hand, so they want to hear it at once and not after half of the jobs. */
public class PlanException extends RuntimeException {
    public PlanException(String message) { super(message); }
}
