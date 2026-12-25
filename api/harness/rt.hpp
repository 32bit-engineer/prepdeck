// Test runtime for C++: a JSON reader, JSON <-> C++ value conversion, and a runner that executes every case in its own process
// (so a crash or an endless loop in the candidate's code is reported as a result instead of ending the run).
// Included after prelude.h and the candidate's code. The generated glue provides `cases`, defined by the generator.
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <pthread.h>
#include <sys/wait.h>
#include <unistd.h>
#ifdef __APPLE__
#include <mach/mach.h>
#endif

struct J {
    enum T { NUL, BOOL, NUM, STR, ARR } t = NUL;
    bool b = false, isint = false;
    long long i = 0;
    double d = 0;
    string s;
    vector<J> a;
};

struct JsonReader {
    const string& s;
    size_t p = 0;
    explicit JsonReader(const string& text) : s(text) {}
    void ws() { while (p < s.size() && isspace((unsigned char)s[p])) p++; }
    J value() {
        ws();
        J j;
        char c = s[p];
        if (c == '[') {
            p++; j.t = J::ARR; ws();
            if (s[p] == ']') { p++; return j; }
            while (true) { j.a.push_back(value()); ws(); if (s[p++] == ']') return j; }
        }
        if (c == '"') {
            p++; j.t = J::STR;
            while (s[p] != '"') {
                char d = s[p++];
                if (d != '\\') { j.s += d; continue; }
                char x = s[p++];
                switch (x) {
                    case 'n': j.s += '\n'; break; case 't': j.s += '\t'; break; case 'r': j.s += '\r'; break;
                    case 'b': j.s += '\b'; break; case 'f': j.s += '\f'; break;
                    case 'u': { unsigned cp = (unsigned)strtoul(s.substr(p, 4).c_str(), nullptr, 16); p += 4; if (cp < 0x80) j.s += (char)cp; else if (cp < 0x800) { j.s += (char)(0xC0 | cp >> 6); j.s += (char)(0x80 | (cp & 0x3F)); } else { j.s += (char)(0xE0 | cp >> 12); j.s += (char)(0x80 | ((cp >> 6) & 0x3F)); j.s += (char)(0x80 | (cp & 0x3F)); } break; }
                    default: j.s += x;
                }
            }
            p++; return j;
        }
        if (s.compare(p, 4, "true") == 0) { p += 4; j.t = J::BOOL; j.b = true; return j; }
        if (s.compare(p, 5, "false") == 0) { p += 5; j.t = J::BOOL; return j; }
        if (s.compare(p, 4, "null") == 0) { p += 4; return j; }
        size_t from = p;
        while (p < s.size() && strchr("+-.eE0123456789", s[p])) p++;
        string n = s.substr(from, p - from);
        j.t = J::NUM;
        j.d = strtod(n.c_str(), nullptr);
        j.isint = n.find_first_of(".eE") == string::npos;
        if (j.isint) { errno = 0; j.i = strtoll(n.c_str(), nullptr, 10); if (errno == ERANGE) j.isint = false; }
        return j;
    }
};
inline J parse_json(const string& text) { JsonReader r(text); return r.value(); }

// ---- JSON -> C++ value
inline void from_json(const J& j, int& o) { o = (int)(j.isint ? j.i : (long long)j.d); }
inline void from_json(const J& j, long long& o) { o = j.isint ? j.i : (long long)j.d; }
inline void from_json(const J& j, double& o) { o = j.isint ? (double)j.i : j.d; }
inline void from_json(const J& j, bool& o) { o = j.b; }
inline void from_json(const J& j, string& o) { o = j.s; }
inline void from_json(const J& j, char& o) { o = j.s.empty() ? ' ' : j.s[0]; }
inline void from_json(const J& j, ListNode*& o) {
    ListNode* head = nullptr;
    for (size_t k = j.a.size(); k-- > 0;) { int v; from_json(j.a[k], v); ListNode* n = new ListNode(v); n->next = head; head = n; }
    o = head;
}
inline void from_json(const J& j, TreeNode*& o) {
    o = nullptr;
    if (j.t != J::ARR || j.a.empty() || j.a[0].t == J::NUL) return;
    int v; from_json(j.a[0], v);
    TreeNode* root = new TreeNode(v);
    deque<TreeNode*> q{root};
    size_t k = 1;
    while (!q.empty() && k < j.a.size()) {
        TreeNode* n = q.front(); q.pop_front();
        if (k < j.a.size()) { if (j.a[k].t != J::NUL) { from_json(j.a[k], v); n->left = new TreeNode(v); q.push_back(n->left); } k++; }
        if (k < j.a.size()) { if (j.a[k].t != J::NUL) { from_json(j.a[k], v); n->right = new TreeNode(v); q.push_back(n->right); } k++; }
    }
    o = root;
}
template <class T> void from_json(const J& j, vector<T>& o) {
    o.clear();
    for (const J& x : j.a) { T e{}; from_json(x, e); o.push_back(e); }
}

// ---- C++ value -> JSON text
inline string quote(const string& s) {
    string r = "\"";
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') { r += '\\'; r += (char)c; }
        else if (c == '\n') r += "\\n"; else if (c == '\t') r += "\\t"; else if (c == '\r') r += "\\r";
        else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); r += b; }
        else r += (char)c;
    }
    return r + "\"";
}
inline string to_json(bool v) { return v ? "true" : "false"; }
inline string to_json(char c) { return quote(string(1, c)); }
inline string to_json(const string& v) { return quote(v); }
inline string to_json(const char* v) { return quote(v); }
inline string to_json(ListNode* p) {
    string r = "[";
    for (int guard = 0; p && guard < 1000000; p = p->next, guard++) { if (r.size() > 1) r += ","; r += to_string(p->val); }
    return r + "]";
}
inline string to_json(TreeNode* root) {
    vector<TreeNode*> q{root};
    vector<string> out;
    for (size_t i = 0; i < q.size() && out.size() < 1000000; i++) {
        TreeNode* n = q[i];
        out.push_back(n ? to_string(n->val) : "null");
        if (n) { q.push_back(n->left); q.push_back(n->right); }
    }
    while (!out.empty() && out.back() == "null") out.pop_back();
    string r = "[";
    for (size_t i = 0; i < out.size(); i++) { if (i) r += ","; r += out[i]; }
    return r + "]";
}
template <class T, typename enable_if<is_integral<T>::value && !is_same<T, bool>::value && !is_same<T, char>::value, int>::type = 0> string to_json(T v) { return to_string((long long)v); }
template <class T, typename enable_if<is_floating_point<T>::value, int>::type = 0> string to_json(T v) { char b[40]; snprintf(b, sizeof b, "%.17g", (double)v); return b; }
template <class T> string to_json(const vector<T>& v) {
    string r = "[";
    for (size_t i = 0; i < v.size(); i++) { if (i) r += ","; r += to_json(T(v[i])); }
    return r + "]";
}

// ---- comparing like the other languages' runners: numbers with a tolerance, an empty list equals null, optional order
inline string text(const J& j) {
    switch (j.t) {
        case J::NUL: return "null";
        case J::BOOL: return j.b ? "true" : "false";
        case J::NUM: return j.isint ? to_string(j.i) : to_json(j.d);
        case J::STR: return quote(j.s);
        default: { string r = "["; for (size_t i = 0; i < j.a.size(); i++) { if (i) r += ","; r += text(j.a[i]); } return r + "]"; }
    }
}
inline bool same(const J& a, const J& b) {
    if (a.t == J::NUL || b.t == J::NUL) { const J& o = a.t == J::NUL ? b : a; return o.t == J::NUL || (o.t == J::ARR && o.a.empty()); }
    if (a.t != b.t) return false;
    switch (a.t) {
        case J::BOOL: return a.b == b.b;
        case J::STR: return a.s == b.s;
        case J::NUM: {
            if (a.isint && b.isint) return a.i == b.i;
            double x = a.isint ? (double)a.i : a.d, y = b.isint ? (double)b.i : b.d;
            return x == y || fabs(x - y) <= 1e-5 * max(1.0, fabs(y));
        }
        default:
            if (a.a.size() != b.a.size()) return false;
            for (size_t i = 0; i < a.a.size(); i++) if (!same(a.a[i], b.a[i])) return false;
            return true;
    }
}
inline J unordered(J j, int depth) {
    if (depth == 0 || j.t != J::ARR) return j;
    for (J& x : j.a) x = unordered(x, depth == 3 ? 1 : depth - 1);
    if (depth == 3) return j;  // only the lists inside are free
    sort(j.a.begin(), j.a.end(), [](const J& x, const J& y) { return text(x) < text(y); });
    return j;
}
inline string cut(const string& t) { return t.size() > 400 ? t.substr(0, 400) + " ..." : t; }

// ---- running a case in a child process with a big stack and a time limit
struct Job { function<string()>* fn; string result; bool threw = false; };
static void* job_main(void* p) {
    Job* job = (Job*)p;
    try { job->result = (*job->fn)(); }
    catch (const exception& e) { job->threw = true; job->result = e.what(); }
    catch (...) { job->threw = true; job->result = "an exception that is not a std::exception"; }
    return nullptr;
}
// returns: 0 finished (out holds the result), 1 threw (out = message), 2 timed out, 3 crashed (out = signal name)
inline int run_isolated(function<string()> fn, string& out, int seconds = 3) {
    int fd[2];
    if (pipe(fd) != 0) { out = "pipe failed"; return 3; }
    fflush(stdout); cout.flush();
    pid_t pid = fork();
    if (pid == 0) {
        close(fd[0]);
#ifdef __APPLE__  // started from an editor such as VS Code, its crash reporter is inherited and would save the whole 512 MB stack of every crash
        task_set_exception_ports(mach_task_self(), EXC_MASK_CRASH | EXC_MASK_CORPSE_NOTIFY, MACH_PORT_NULL, EXCEPTION_DEFAULT, THREAD_STATE_NONE);
#endif
        alarm(seconds);
        Job job{&fn, "", false};
        pthread_attr_t attr; pthread_attr_init(&attr); pthread_attr_setstacksize(&attr, 512u << 20);
        pthread_t th;
        if (pthread_create(&th, &attr, job_main, &job) != 0) job_main(&job); else pthread_join(th, nullptr);
        cout.flush(); fflush(stdout);
        string msg = (job.threw ? "E" : "R") + job.result;
        size_t off = 0;
        while (off < msg.size()) { ssize_t w = write(fd[1], msg.data() + off, msg.size() - off); if (w <= 0) break; off += (size_t)w; }
        _exit(0);
    }
    close(fd[1]);
    string data; char buf[65536]; ssize_t n;
    while ((n = read(fd[0], buf, sizeof buf)) > 0) data.append(buf, (size_t)n);
    close(fd[0]);
    int status = 0;
    waitpid(pid, &status, 0);
    if (WIFSIGNALED(status)) {
        int sig = WTERMSIG(status);
        if (sig == SIGALRM) return 2;
        out = sig == SIGKILL ? "used too much memory" : sig == SIGSEGV || sig == SIGBUS ? "segmentation fault (a bad pointer, or recursion that never ends)" : sig == SIGABRT ? "aborted (an uncaught exception, a failed assert or a bad free)" : sig == SIGFPE ? "arithmetic error (division by zero?)" : "killed by signal " + to_string(sig);
        return 3;
    }
    if (data.empty()) { out = "no result"; return 3; }
    out = data.substr(1);
    return data[0] == 'E' ? 1 : 0;
}
