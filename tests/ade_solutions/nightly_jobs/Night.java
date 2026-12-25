import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

public class Night {
    public Map<String, Result> run(List<Job> jobs) {
        Map<String, Result> results = new LinkedHashMap<>();
        for (Job job : plan(jobs)) {
            boolean ready = job.needs().stream().allMatch(need -> results.get(need) == Result.DONE);
            results.put(job.name(), ready ? attempt(job) : Result.SKIPPED);
        }
        return results;
    }

    private static Result attempt(Job job) {
        for (int i = 0; i < Math.max(1, job.tries()); i++) {
            try {
                job.work().run();
                return Result.DONE;
            } catch (Exception e) {
                System.err.println(job.name() + ": " + e.getMessage());
            }
        }
        return Result.FAILED;
    }

    private static List<Job> plan(List<Job> jobs) {
        Set<String> known = new HashSet<>();
        for (Job job : jobs) known.add(job.name());
        for (Job job : jobs) {
            for (String need : job.needs()) {
                if (!known.contains(need)) throw new PlanException(job.name() + " needs " + need + ", which does not exist.");
            }
        }
        List<Job> left = new ArrayList<>(jobs), order = new ArrayList<>();
        Set<String> placed = new HashSet<>();
        while (!left.isEmpty()) {
            Job next = left.stream().filter(job -> placed.containsAll(job.needs())).findFirst()
                .orElseThrow(() -> new PlanException("These jobs wait for each other: " + left.stream().map(Job::name).toList()));
            left.remove(next);
            placed.add(next.name());
            order.add(next);
        }
        return order;
    }
}
