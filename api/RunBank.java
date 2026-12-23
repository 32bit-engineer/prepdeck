import java.lang.reflect.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;

/** Feeds JSON test cases from cases.tsv into a method of Solution. args: method, ordering (0 to 3, see bank.ORDER), "quiet" or "all". */
public class RunBank {
    // ---- a JSON reader for the subset the cases use
    static String s; static int i;
    static Object parse(String text) { s = text; i = 0; return value(); }
    static void ws() { while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++; }
    static Object value() {
        ws();
        char c = s.charAt(i);
        if (c == '[') {
            i++; List<Object> out = new ArrayList<>();
            ws();
            if (s.charAt(i) == ']') { i++; return out; }
            while (true) { out.add(value()); ws(); if (s.charAt(i++) == ']') return out; }
        }
        if (c == '"') {
            i++; StringBuilder b = new StringBuilder();
            while (s.charAt(i) != '"') {
                char d = s.charAt(i++);
                if (d != '\\') { b.append(d); continue; }
                char x = s.charAt(i++);
                switch (x) {
                    case 'n': b.append('\n'); break; case 't': b.append('\t'); break; case 'r': b.append('\r'); break;
                    case 'b': b.append('\b'); break; case 'f': b.append('\f'); break;
                    case 'u': b.append((char) Integer.parseInt(s.substring(i, i + 4), 16)); i += 4; break;
                    default: b.append(x);
                }
            }
            i++; return b.toString();
        }
        if (s.startsWith("true", i)) { i += 4; return true; }
        if (s.startsWith("false", i)) { i += 5; return false; }
        if (s.startsWith("null", i)) { i += 4; return null; }
        int from = i;
        while (i < s.length() && "+-.eE0123456789".indexOf(s.charAt(i)) >= 0) i++;
        String n = s.substring(from, i);
        if (n.contains(".") || n.contains("e") || n.contains("E")) return Double.valueOf(n);
        return Long.valueOf(n);
    }

    // ---- JSON value -> the parameter type the method declares
    static Object convert(Object v, Type t) {
        if (t instanceof ParameterizedType) {
            Type inner = ((ParameterizedType) t).getActualTypeArguments()[0];
            List<Object> out = new ArrayList<>();
            for (Object x : (List<?>) v) out.add(convert(x, inner));
            return out;
        }
        Class<?> c = (Class<?>) t;
        if (c == int.class || c == Integer.class) return ((Number) v).intValue();
        if (c == long.class || c == Long.class) return ((Number) v).longValue();
        if (c == double.class || c == Double.class) return ((Number) v).doubleValue();
        if (c == boolean.class || c == Boolean.class) return v;
        if (c == String.class) return v;
        if (c == char.class || c == Character.class) return ((String) v).charAt(0);
        if (c == TreeNode.class) return tree((List<?>) v);
        if (c == ListNode.class) return list((List<?>) v);
        if (c.isArray()) {
            List<?> l = (List<?>) v;
            Object out = Array.newInstance(c.getComponentType(), l.size());
            for (int k = 0; k < l.size(); k++) Array.set(out, k, convert(l.get(k), c.getComponentType()));
            return out;
        }
        throw new IllegalArgumentException("The test runner can't build a " + c.getSimpleName() + ". Keep the parameter types from the starter code.");
    }
    static TreeNode tree(List<?> v) {
        if (v == null || v.isEmpty() || v.get(0) == null) return null;
        TreeNode root = new TreeNode(((Number) v.get(0)).intValue());
        ArrayDeque<TreeNode> q = new ArrayDeque<>();
        q.add(root);
        int k = 1;
        while (!q.isEmpty() && k < v.size()) {
            TreeNode n = q.poll();
            if (k < v.size()) { Object x = v.get(k++); if (x != null) { n.left = new TreeNode(((Number) x).intValue()); q.add(n.left); } }
            if (k < v.size()) { Object x = v.get(k++); if (x != null) { n.right = new TreeNode(((Number) x).intValue()); q.add(n.right); } }
        }
        return root;
    }
    static ListNode list(List<?> v) {
        if (v == null) return null;
        ListNode head = null;
        for (int k = v.size() - 1; k >= 0; k--) { ListNode n = new ListNode(((Number) v.get(k)).intValue()); n.next = head; head = n; }
        return head;
    }

    // ---- result -> the same shape the JSON reader produces
    static Object plain(Object o) {
        if (o == null) return null;
        if (o instanceof Integer || o instanceof Long || o instanceof Short || o instanceof Byte) return ((Number) o).longValue();
        if (o instanceof Float || o instanceof Double) return ((Number) o).doubleValue();
        if (o instanceof Character) return o.toString();
        if (o instanceof TreeNode) {
            List<Object> out = new ArrayList<>();
            LinkedList<TreeNode> q = new LinkedList<>();
            q.add((TreeNode) o);
            while (!q.isEmpty() && out.size() < 1000000) {
                TreeNode n = q.poll();
                out.add(n == null ? null : (Object) Long.valueOf(n.val));
                if (n != null) { q.add(n.left); q.add(n.right); }
            }
            while (!out.isEmpty() && out.get(out.size() - 1) == null) out.remove(out.size() - 1);
            return out;
        }
        if (o instanceof ListNode) {
            List<Object> out = new ArrayList<>();
            for (ListNode n = (ListNode) o; n != null && out.size() < 1000000; n = n.next) out.add(Long.valueOf(n.val));
            return out;
        }
        if (o.getClass().isArray()) {
            List<Object> out = new ArrayList<>();
            for (int k = 0; k < Array.getLength(o); k++) out.add(plain(Array.get(o, k)));
            return out;
        }
        if (o instanceof Collection) {
            List<Object> out = new ArrayList<>();
            for (Object x : (Collection<?>) o) out.add(plain(x));
            return out;
        }
        return o;
    }
    static String text(Object o) {
        if (o instanceof String) return "\"" + ((String) o).replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
        if (o instanceof List) {
            StringBuilder b = new StringBuilder("[");
            for (Object x : (List<?>) o) { if (b.length() > 1) b.append(","); b.append(text(x)); }
            return b.append("]").toString();
        }
        return String.valueOf(o);
    }
    static boolean same(Object a, Object b) {
        if (a == null || b == null) {
            Object other = a == null ? b : a;  // an empty tree or list is [] in the data and null in Java
            return other == null || (other instanceof List && ((List<?>) other).isEmpty());
        }
        if (a instanceof Number && b instanceof Number) {
            if (a instanceof Long && b instanceof Long) return a.equals(b);
            double x = ((Number) a).doubleValue(), y = ((Number) b).doubleValue();
            return x == y || Math.abs(x - y) <= 1e-5 * Math.max(1, Math.abs(y));
        }
        if (a instanceof List && b instanceof List) {
            List<?> x = (List<?>) a, y = (List<?>) b;
            if (x.size() != y.size()) return false;
            for (int k = 0; k < x.size(); k++) if (!same(x.get(k), y.get(k))) return false;
            return true;
        }
        return a.equals(b);
    }
    static Object unordered(Object o, int depth) {
        if (depth == 0 || !(o instanceof List)) return o;
        List<Object> out = new ArrayList<>();
        for (Object x : (List<?>) o) out.add(unordered(x, depth == 3 ? 1 : depth - 1));
        if (depth == 3) return out;  // only the lists inside are free
        out.sort(Comparator.comparing(RunBank::text));
        return out;
    }
    static String cut(String t) { return t.length() > 400 ? t.substring(0, 400) + " ..." : t; }

    public static void main(String[] argv) throws Throwable {
        String name = argv[0];
        int ordering = Integer.parseInt(argv[1]);
        boolean quiet = argv[2].equals("quiet");
        List<String> lines = Files.readAllLines(Path.of("cases.tsv"));
        int passed = 0, shown = 0, n = 0;
        for (String line : lines) {
            n++;
            int tab = line.indexOf('\t');
            String input = line.substring(0, tab);
            List<?> given = (List<?>) parse(input);
            Object expected = parse(line.substring(tab + 1));
            Method found = null;
            for (Method m : Solution.class.getDeclaredMethods())
                if (m.getName().equals(name) && m.getParameterCount() == given.size()) { found = m; break; }
            if (found == null) { System.out.println("ERROR  Solution has no method " + name + " with " + given.size() + " parameter(s)."); return; }
            final Method method = found;
            method.setAccessible(true);
            String call = cut(name + "(" + input.substring(1, input.length() - 1) + ")");
            Object[] args = new Object[given.size()];
            try {
                for (int k = 0; k < args.length; k++) args[k] = convert(given.get(k), method.getGenericParameterTypes()[k]);
            } catch (ClassCastException | IllegalArgumentException | NullPointerException e) {
                System.out.println("ERROR  Test " + n + "  " + call + "\n      These values don't fit the method's parameters: " + e.getMessage());
                continue;
            }
            FutureTask<Object> task = new FutureTask<>(() -> method.invoke(new Solution(), args));
            Thread t = new Thread(null, task, "solution", 1L << 27);
            t.setDaemon(true);
            t.start();
            try {
                Object got = plain(task.get(3, TimeUnit.SECONDS));
                boolean ok = same(unordered(got, ordering), unordered(expected, ordering));
                if (ok) passed++;
                if (ok && !quiet) System.out.println("PASS  Test " + n + "  " + call + "  ->  " + cut(text(got)));
                if (!ok && (!quiet || shown++ < 3)) System.out.println("FAIL  Test " + n + "  " + call + "\n      expected: " + cut(text(expected)) + "\n      got:      " + cut(text(got)));
            } catch (TimeoutException e) {
                System.out.println("TIMEOUT  Test " + n + "  " + call + "\n      took longer than 3s. Infinite loop, or too slow. Remaining tests skipped.");
                System.exit(0);
            } catch (ExecutionException e) {
                Throwable cause = e.getCause() instanceof InvocationTargetException ? e.getCause().getCause() : e.getCause();
                if (!quiet || shown++ < 3) {
                    System.out.println("ERROR  Test " + n + "  " + call);
                    StackTraceElement[] trace = cause.getStackTrace();
                    System.out.println("      " + cause);
                    for (int k = 0; k < Math.min(4, trace.length); k++) System.out.println("        at " + trace[k]);
                }
            }
        }
        System.out.println("\n" + passed + "/" + lines.size() + " tests passed");
        System.exit(0);
    }
}
