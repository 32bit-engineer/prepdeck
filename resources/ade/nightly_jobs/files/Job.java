import java.util.List;

/** needs: names of the jobs that have to be done first. tries: how often it may be started before it counts as failed; some of them talk to flaky servers. */
public record Job(String name, List<String> needs, int tries, Work work) {
    public interface Work {
        void run() throws Exception;
    }
}
