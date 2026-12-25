import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public class Night {
    /** Runs the jobs one at a time and tells what became of each. People put the urgent ones at the top of the file, so that order counts wherever nothing else decides. */
    public Map<String, Result> run(List<Job> jobs) {
        Map<String, Result> results = new LinkedHashMap<>();
        for (Job job : jobs) {
            // TODO: needs, tries, and jobs that break
            try {
                job.work().run();
            } catch (Exception e) {
                throw new RuntimeException(job.name() + " broke the night", e);
            }
            results.put(job.name(), Result.DONE);
        }
        return results;
    }
}
