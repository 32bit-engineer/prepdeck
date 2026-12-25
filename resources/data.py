# Interview types shown in the UI as (label, value). Values map to prompt keys in resources/prompts.py
interview_types = [
    ("DSA / Coding", "coding"),
    ("LLD (OOD / machine coding)", "lld"),
    ("HLD (System design)", "system_design"),
    ("Resume grill (your projects)", "resume"),
    ("Backend concepts grill", "concepts"),
    ("SQL", "sql"),
    ("Custom", "custom"),
    ("Build with AI", "ade"),
]

topic_lists = {
    "coding": [
        "Sliding Window", "Two Pointers", "Prefix Sums / Hashing", "Binary Search (incl. on answer)",
        "Monotonic Stack / Queue", "Heaps / Top-K", "Intervals", "Linked Lists", "Trees (DFS/BFS)",
        "Binary Search Trees", "Graphs (BFS/DFS)", "Topological Sort", "Union-Find", "Shortest Paths (Dijkstra/0-1 BFS)",
        "Backtracking", "1D Dynamic Programming", "2D DP / Knapsack", "DP on Strings", "Tries", "Bit Manipulation",
        "Greedy", "Design a Data Structure (LRU/LFU/etc.)", "Matrix / Grid", "Math & Number Theory",
    ],
    "lld": [
        "Parking Lot", "LRU / LFU Cache", "Rate Limiter (in-process)", "Splitwise / Expense Sharing", "BookMyShow / Movie Booking",
        "Elevator System", "Vending Machine", "Snake & Ladder / Chess", "Logging Framework", "In-memory Pub-Sub / Message Queue",
        "Hotel Booking (inventory + holds)", "Wallet / Payment Gateway", "Workflow Engine (DAG of steps)", "Cab Booking",
        "Inventory & Order Management", "Notification Service (multi-channel)", "Task Scheduler (cron-like)", "Library Management",
    ],
    "system_design": [
        "URL Shortener", "Distributed Rate Limiter", "Notification System", "Chat App (WhatsApp)", "News Feed", "Distributed Cache",
        "Travel/Hotel Booking with Supplier Aggregation", "Payment System", "Ride Hailing (Uber)", "Typeahead / Autocomplete",
        "Distributed Job Scheduler / Workflow Orchestrator", "Flash-sale Ticket Booking", "Video Streaming", "Search with Elasticsearch",
        "Multi-tenant SaaS with SSO/RBAC", "Metrics & Logging Platform", "Kafka-based Event Pipeline", "Key-Value Store",
        "Web Crawler", "Google Docs (collaborative editing)",
    ],
    "resume": [
        "Whole resume (interviewer picks)", "Latency / performance wins", "Architecture & design decisions",
        "Multi-tenancy, auth, SSO, RBAC", "Payments & third-party integrations", "Microservices & migrations",
        "Data stores (Postgres, Redis, MySQL, Mongo, ES)", "Kafka / async processing", "Production incidents & debugging",
        "Behavioral (STAR) on resume projects",
    ],
    "concepts": [
        "Java concurrency & virtual threads", "JVM memory & GC", "Collections internals (HashMap, ConcurrentHashMap)",
        "Spring Boot internals (IoC, AOP, @Transactional)", "JPA/Hibernate (N+1, lazy loading, locking)",
        "PostgreSQL indexing & query plans", "Transactions & isolation levels", "Redis (structures, eviction, persistence, cluster)",
        "Kafka (partitions, consumer groups, delivery semantics)", "Microservice patterns (saga, outbox, circuit breaker)",
        "REST / HTTP / gRPC", "Caching strategies & consistency", "OS (processes, threads, memory, scheduling)",
        "Networking (TCP, TLS, DNS, load balancers)", "Docker & Kubernetes", "CAP, consistency models, consensus",
        "Security (OAuth2, OIDC, JWT, SAML)", "Node.js event loop & async",
    ],
    "sql": [
        "Complex Joins", "Subqueries & CTEs", "Aggregation and Grouping", "Window Functions", "Indexing and Performance Tuning",
        "Database Design & Normalization", "Concurrency Control & Locking", "Transaction Management",
    ],
    "custom": ["Specify any topic"],
    "ade": ["Warmup"],  # the codebases of the build round are in resources/ade
}

fixed_messages = {
    "intro": "Hi! Pick an interview type and click 'Generate a problem' to start.",
    "start": "Read the problem. Type your thoughts or clarifying questions below (Enter to send). Put code/notes in the editor - it is sent with your next message. Type 'hint' if stuck.",
    "start_practice": "Read the problem and give it a try. Ask the AI teacher how to approach it, why a choice works, or what goes wrong with another. Your code in the editor is sent with each message.",
    "start_ade": "Talk or type. Answer in your own words, one question at a time. When you are both done, press Go to the build round.",
    "intro_ade": "Hi, and thanks for coming. I am the AI interviewer for the first part. We will talk for a few minutes about your work and the ideas behind it, then you build something small without me. To start: who are you, and what have you worked on lately?",
    "intro_ade_known": "Thanks for telling me a bit about yourself. Now a few questions about your work and the ideas behind it, and then you build something small without me. To start: pick something you built lately. What was the hardest decision in it, and why?",
    "start_build": "The interviewer has left and comes back for the review. I am a limited assistant: I explain syntax, APIs and error messages, and tell you where things are in the code. I do not design or write the feature, and I can be wrong, so check what I say.",
    "start_review": "I am back, and I have your changes in front of me. We have a few minutes. To start: what did you build, and which decision along the way was the hardest?",
    "start_build_agent": "The interviewer has left and comes back for the review. I am your coding agent. I can read your files, run the checks and propose changes, and nothing changes until you accept it. I can be wrong, so read what I propose. What should I do first?",
    "end": "Interview over. Your scored debrief is coming up.",
    "error": "An error occurred. Please try again.",
}

# Progress is graded per group. DSA: every pattern is its own group. LLD / HLD topics are single problems,
# so similar ones are grouped together.
topic_groups = {
    "lld": {
        "Booking & inventory": ["BookMyShow / Movie Booking", "Hotel Booking (inventory + holds)", "Cab Booking", "Parking Lot", "Inventory & Order Management", "Library Management"],
        "State machines & games": ["Elevator System", "Vending Machine", "Snake & Ladder / Chess"],
        "Infrastructure components": ["LRU / LFU Cache", "Rate Limiter (in-process)", "Logging Framework", "In-memory Pub-Sub / Message Queue", "Task Scheduler (cron-like)", "Workflow Engine (DAG of steps)", "Notification Service (multi-channel)"],
        "Money & transactions": ["Splitwise / Expense Sharing", "Wallet / Payment Gateway"],
    },
    "system_design": {
        "Read-heavy & caching": ["URL Shortener", "Distributed Cache", "Typeahead / Autocomplete", "News Feed", "Key-Value Store"],
        "Real-time & collaboration": ["Chat App (WhatsApp)", "Ride Hailing (Uber)", "Google Docs (collaborative editing)", "Notification System"],
        "Transactions & consistency": ["Travel/Hotel Booking with Supplier Aggregation", "Payment System", "Flash-sale Ticket Booking", "Multi-tenant SaaS with SSO/RBAC"],
        "Async & data pipelines": ["Distributed Job Scheduler / Workflow Orchestrator", "Metrics & Logging Platform", "Kafka-based Event Pipeline", "Web Crawler", "Distributed Rate Limiter"],
        "Search & media": ["Video Streaming", "Search with Elasticsearch"],
    },
}
