// What each language's standard library offers, for the editor's suggestions: the members of the common types with their signatures and what
// they return (so `s.trim().` and `map.entrySet().iterator().next().` keep resolving), the static members of classes and modules, and the names
// that are available without a dot. JavaScript is not here: Monaco's own TypeScript service knows its library.
//
// A type is written   "Name<P1,P2> : Super, Super2": "member member ..."
// A member is         name(paramTypes):ReturnType   a method;   name:Type   a field;   +  in front of either makes it static.
// A type parameter (E, K, V, T) is replaced by the arguments of the variable's type, so a List<Seat> returns a Seat from get().
// Subtypes use the same parameter names as the type they extend, so the members carry over unchanged.
(function (root) {
  const JAVA = {
    "Object": "equals(Object):boolean hashCode():int toString():String getClass():Class",
    "Class": "getName():String getSimpleName():String",
    "CharSequence": "length():int charAt(int):char subSequence(int,int):CharSequence isEmpty():boolean toString():String chars():IntStream",
    "Comparable<T>": "compareTo(T):int",
    "String : CharSequence, Comparable": "charAt(int):char codePointAt(int):int compareTo(String):int compareToIgnoreCase(String):int concat(String):String contains(CharSequence):boolean "
      + "endsWith(String):boolean startsWith(String):boolean startsWith(String,int):boolean equalsIgnoreCase(String):boolean indexOf(String):int indexOf(int):int indexOf(String,int):int "
      + "lastIndexOf(String):int lastIndexOf(int):int isBlank():boolean isEmpty():boolean length():int matches(String):boolean repeat(int):String replace(CharSequence,CharSequence):String "
      + "replaceAll(String,String):String replaceFirst(String,String):String split(String):String[] split(String,int):String[] strip():String stripLeading():String stripTrailing():String "
      + "substring(int):String substring(int,int):String toCharArray():char[] toLowerCase():String toUpperCase():String trim():String lines():Stream<String> intern():String getBytes():byte[] formatted(Object...):String "
      + "+valueOf(Object):String +valueOf(char[]):String +format(String,Object...):String +join(CharSequence,Object...):String +copyValueOf(char[]):String +CASE_INSENSITIVE_ORDER:Comparator<String>",
    "StringBuilder : CharSequence": "append(Object):StringBuilder insert(int,Object):StringBuilder delete(int,int):StringBuilder deleteCharAt(int):StringBuilder reverse():StringBuilder "
      + "replace(int,int,String):StringBuilder setCharAt(int,char):void setLength(int):void indexOf(String):int lastIndexOf(String):int capacity():int substring(int):String substring(int,int):String compareTo(StringBuilder):int",
    "StringBuffer : StringBuilder": "",
    "StringJoiner": "add(CharSequence):StringJoiner setEmptyValue(CharSequence):StringJoiner length():int toString():String",
    "Number": "intValue():int longValue():long doubleValue():double floatValue():float shortValue():short byteValue():byte",
    "Integer : Number, Comparable": "compareTo(Integer):int equals(Object):boolean +parseInt(String):int +parseInt(String,int):int +valueOf(int):Integer +valueOf(String):Integer +toString(int):String +toString(int,int):String "
      + "+toBinaryString(int):String +toHexString(int):String +toOctalString(int):String +compare(int,int):int +max(int,int):int +min(int,int):int +sum(int,int):int +signum(int):int +bitCount(int):int "
      + "+reverse(int):int +highestOneBit(int):int +lowestOneBit(int):int +numberOfLeadingZeros(int):int +numberOfTrailingZeros(int):int +MAX_VALUE:int +MIN_VALUE:int +hashCode(int):int",
    "Long : Number, Comparable": "compareTo(Long):int +parseLong(String):long +valueOf(long):Long +valueOf(String):Long +toString(long):String +toBinaryString(long):String +toHexString(long):String +compare(long,long):int "
      + "+max(long,long):long +min(long,long):long +sum(long,long):long +bitCount(long):int +numberOfTrailingZeros(long):int +numberOfLeadingZeros(long):int +MAX_VALUE:long +MIN_VALUE:long",
    "Short : Number": "+parseShort(String):short +MAX_VALUE:short +MIN_VALUE:short",
    "Byte : Number": "+parseByte(String):byte +MAX_VALUE:byte +MIN_VALUE:byte",
    "Double : Number, Comparable": "compareTo(Double):int isNaN():boolean isInfinite():boolean +parseDouble(String):double +valueOf(double):Double +valueOf(String):Double +toString(double):String +compare(double,double):int "
      + "+isNaN(double):boolean +isInfinite(double):boolean +max(double,double):double +min(double,double):double +sum(double,double):double +MAX_VALUE:double +MIN_VALUE:double +POSITIVE_INFINITY:double +NEGATIVE_INFINITY:double +NaN:double",
    "Float : Number": "+parseFloat(String):float +valueOf(float):Float +MAX_VALUE:float +MIN_VALUE:float",
    "Boolean : Comparable": "booleanValue():boolean +parseBoolean(String):boolean +valueOf(boolean):Boolean +toString(boolean):String +TRUE:Boolean +FALSE:Boolean +logicalAnd(boolean,boolean):boolean +logicalOr(boolean,boolean):boolean +logicalXor(boolean,boolean):boolean",
    "Character : Comparable": "charValue():char compareTo(Character):int +isDigit(char):boolean +isLetter(char):boolean +isLetterOrDigit(char):boolean +isAlphabetic(int):boolean +isUpperCase(char):boolean +isLowerCase(char):boolean "
      + "+isWhitespace(char):boolean +toUpperCase(char):char +toLowerCase(char):char +toString(char):String +valueOf(char):Character +getNumericValue(char):int +digit(char,int):int +forDigit(int,int):char +compare(char,char):int +MAX_VALUE:char +MIN_VALUE:char",
    "Math": "+abs(int):int +max(int,int):int +min(int,int):int +pow(double,double):double +sqrt(double):double +cbrt(double):double +floor(double):double +ceil(double):double +round(double):long +rint(double):double +random():double "
      + "+floorDiv(int,int):int +floorMod(int,int):int +hypot(double,double):double +log(double):double +log10(double):double +exp(double):double +sin(double):double +cos(double):double +tan(double):double +atan2(double,double):double "
      + "+signum(double):double +toRadians(double):double +toDegrees(double):double +addExact(int,int):int +multiplyExact(int,int):int +subtractExact(int,int):int +toIntExact(long):int +clamp(long,int,int):int +PI:double +E:double",
    "Objects": "+equals(Object,Object):boolean +hash(Object...):int +hashCode(Object):int +isNull(Object):boolean +nonNull(Object):boolean +requireNonNull(T):T +requireNonNullElse(T,T):T +toString(Object):String +compare(T,T,Comparator):int",
    "System": "+currentTimeMillis():long +nanoTime():long +arraycopy(Object,int,Object,int,int):void +exit(int):void +getProperty(String):String +getenv(String):String +lineSeparator():String +identityHashCode(Object):int +out:PrintStream +err:PrintStream +in:InputStream",
    "PrintStream": "println(Object):void print(Object):void printf(String,Object...):PrintStream format(String,Object...):PrintStream flush():void",
    "Thread": "start():void run():void join():void join(long):void interrupt():void isInterrupted():boolean isAlive():boolean getName():String setName(String):void setDaemon(boolean):void getId():long +sleep(long):void +currentThread():Thread +yield():void",
    "Throwable": "getMessage():String getCause():Throwable printStackTrace():void getStackTrace():StackTraceElement[] toString():String addSuppressed(Throwable):void getLocalizedMessage():String",
    "Exception : Throwable": "", "RuntimeException : Exception": "", "Error : Throwable": "", "IllegalArgumentException : RuntimeException": "", "IllegalStateException : RuntimeException": "",
    "Random": "nextInt():int nextInt(int):int nextInt(int,int):int nextLong():long nextDouble():double nextBoolean():boolean nextGaussian():double setSeed(long):void ints(long,int,int):IntStream",
    "Scanner": "next():String nextLine():String nextInt():int nextLong():long nextDouble():double nextBoolean():boolean hasNext():boolean hasNextLine():boolean hasNextInt():boolean close():void",
    "UUID": "toString():String +randomUUID():UUID +fromString(String):UUID",
    "BigInteger : Number, Comparable": "add(BigInteger):BigInteger subtract(BigInteger):BigInteger multiply(BigInteger):BigInteger divide(BigInteger):BigInteger mod(BigInteger):BigInteger pow(int):BigInteger "
      + "gcd(BigInteger):BigInteger negate():BigInteger abs():BigInteger signum():int compareTo(BigInteger):int modPow(BigInteger,BigInteger):BigInteger isProbablePrime(int):boolean sqrt():BigInteger +valueOf(long):BigInteger +ZERO:BigInteger +ONE:BigInteger +TWO:BigInteger +TEN:BigInteger",
    "BigDecimal : Number, Comparable": "add(BigDecimal):BigDecimal subtract(BigDecimal):BigDecimal multiply(BigDecimal):BigDecimal divide(BigDecimal):BigDecimal divide(BigDecimal,int,RoundingMode):BigDecimal setScale(int,RoundingMode):BigDecimal "
      + "compareTo(BigDecimal):int negate():BigDecimal abs():BigDecimal signum():int scale():int +valueOf(double):BigDecimal +ZERO:BigDecimal +ONE:BigDecimal +TEN:BigDecimal",
    "AtomicInteger : Number": "get():int set(int):void incrementAndGet():int getAndIncrement():int decrementAndGet():int getAndDecrement():int addAndGet(int):int getAndAdd(int):int compareAndSet(int,int):boolean updateAndGet(IntUnaryOperator):int",
    "AtomicLong : Number": "get():long set(long):void incrementAndGet():long getAndIncrement():long decrementAndGet():long addAndGet(long):long compareAndSet(long,long):boolean",
    "AtomicBoolean": "get():boolean set(boolean):void compareAndSet(boolean,boolean):boolean getAndSet(boolean):boolean",
    "AtomicReference<V>": "get():V set(V):void compareAndSet(V,V):boolean getAndSet(V):V updateAndGet(UnaryOperator):V",
    "ReentrantLock": "lock():void unlock():void tryLock():boolean newCondition():Condition isLocked():boolean",
    "ExecutorService": "submit(Runnable):Future execute(Runnable):void shutdown():void shutdownNow():List<Runnable> awaitTermination(long,TimeUnit):boolean isShutdown():boolean invokeAll(Collection):List<Future>",
    "Executors": "+newFixedThreadPool(int):ExecutorService +newCachedThreadPool():ExecutorService +newSingleThreadExecutor():ExecutorService +newScheduledThreadPool(int):ExecutorService +newVirtualThreadPerTaskExecutor():ExecutorService",
    "Future<V>": "get():V get(long,TimeUnit):V isDone():boolean cancel(boolean):boolean isCancelled():boolean",
    "CompletableFuture<T> : Future": "thenApply(Function):CompletableFuture<T> thenAccept(Consumer):CompletableFuture<Void> thenCompose(Function):CompletableFuture<T> thenCombine(CompletionStage,BiFunction):CompletableFuture<T> exceptionally(Function):CompletableFuture<T> join():T complete(T):boolean "
      + "+supplyAsync(Supplier):CompletableFuture<T> +runAsync(Runnable):CompletableFuture<Void> +allOf(CompletableFuture...):CompletableFuture<Void> +completedFuture(T):CompletableFuture<T>",
    "TimeUnit": "sleep(long):void toMillis(long):long toSeconds(long):long +SECONDS:TimeUnit +MILLISECONDS:TimeUnit +MINUTES:TimeUnit +NANOSECONDS:TimeUnit +HOURS:TimeUnit +DAYS:TimeUnit",
    "Iterator<E>": "hasNext():boolean next():E remove():void forEachRemaining(Consumer):void",
    "ListIterator<E> : Iterator": "hasPrevious():boolean previous():E nextIndex():int previousIndex():int set(E):void add(E):void",
    "Iterable<E>": "iterator():Iterator<E> forEach(Consumer):void spliterator():Spliterator<E>",
    "Collection<E> : Iterable": "add(E):boolean addAll(Collection):boolean clear():void contains(Object):boolean containsAll(Collection):boolean isEmpty():boolean remove(Object):boolean removeAll(Collection):boolean "
      + "removeIf(Predicate):boolean retainAll(Collection):boolean size():int stream():Stream<E> parallelStream():Stream<E> toArray():Object[]",
    "List<E> : Collection": "get(int):E set(int,E):E add(int,E):void addAll(int,Collection):boolean remove(int):E indexOf(Object):int lastIndexOf(Object):int subList(int,int):List<E> sort(Comparator):void replaceAll(UnaryOperator):void "
      + "listIterator():ListIterator<E> getFirst():E getLast():E removeFirst():E removeLast():E addFirst(E):void addLast(E):void reversed():List<E> +of(E...):List<E> +copyOf(Collection):List<E>",
    "ArrayList<E> : List": "ensureCapacity(int):void trimToSize():void", "Vector<E> : List": "elementAt(int):E addElement(E):void firstElement():E lastElement():E",
    "Stack<E> : Vector": "push(E):E pop():E peek():E empty():boolean search(Object):int",
    "Queue<E> : Collection": "offer(E):boolean poll():E peek():E element():E remove():E",
    "Deque<E> : Queue": "addFirst(E):void addLast(E):void offerFirst(E):boolean offerLast(E):boolean pollFirst():E pollLast():E peekFirst():E peekLast():E removeFirst():E removeLast():E getFirst():E getLast():E "
      + "push(E):void pop():E descendingIterator():Iterator<E> removeFirstOccurrence(Object):boolean",
    "LinkedList<E> : List, Deque": "", "ArrayDeque<E> : Deque": "", "PriorityQueue<E> : Queue": "comparator():Comparator<E>", "ConcurrentLinkedQueue<E> : Queue": "", "LinkedBlockingQueue<E> : Queue": "put(E):void take():E", "BlockingQueue<E> : Queue": "put(E):void take():E",
    "Set<E> : Collection": "+of(E...):Set<E> +copyOf(Collection):Set<E>", "HashSet<E> : Set": "", "LinkedHashSet<E> : Set": "",
    "SortedSet<E> : Set": "first():E last():E headSet(E):SortedSet<E> tailSet(E):SortedSet<E> subSet(E,E):SortedSet<E>",
    "NavigableSet<E> : SortedSet": "floor(E):E ceiling(E):E lower(E):E higher(E):E pollFirst():E pollLast():E descendingSet():NavigableSet<E> descendingIterator():Iterator<E> headSet(E,boolean):NavigableSet<E> tailSet(E,boolean):NavigableSet<E>",
    "TreeSet<E> : NavigableSet": "",
    "Map<K,V>": "clear():void containsKey(Object):boolean containsValue(Object):boolean entrySet():Set<Entry<K,V>> get(Object):V getOrDefault(Object,V):V isEmpty():boolean keySet():Set<K> put(K,V):V putAll(Map):void putIfAbsent(K,V):V "
      + "remove(Object):V remove(Object,Object):boolean replace(K,V):V size():int values():Collection<V> compute(K,BiFunction):V computeIfAbsent(K,Function):V computeIfPresent(K,BiFunction):V merge(K,V,BiFunction):V forEach(BiConsumer):void replaceAll(BiFunction):void "
      + "+of(K,V):Map<K,V> +entry(K,V):Entry<K,V> +copyOf(Map):Map<K,V> +ofEntries(Entry...):Map<K,V>",
    "Entry<K,V>": "getKey():K getValue():V setValue(V):V +comparingByKey():Comparator +comparingByValue():Comparator",
    "HashMap<K,V> : Map": "", "LinkedHashMap<K,V> : Map": "", "Hashtable<K,V> : Map": "", "ConcurrentHashMap<K,V> : Map": "", "EnumMap<K,V> : Map": "", "WeakHashMap<K,V> : Map": "", "IdentityHashMap<K,V> : Map": "",
    "SortedMap<K,V> : Map": "firstKey():K lastKey():K headMap(K):SortedMap<K,V> tailMap(K):SortedMap<K,V> subMap(K,K):SortedMap<K,V>",
    "NavigableMap<K,V> : SortedMap": "firstEntry():Entry<K,V> lastEntry():Entry<K,V> floorEntry(K):Entry<K,V> ceilingEntry(K):Entry<K,V> lowerEntry(K):Entry<K,V> higherEntry(K):Entry<K,V> floorKey(K):K ceilingKey(K):K lowerKey(K):K higherKey(K):K "
      + "pollFirstEntry():Entry<K,V> pollLastEntry():Entry<K,V> descendingMap():NavigableMap<K,V> descendingKeySet():NavigableSet<K> navigableKeySet():NavigableSet<K> headMap(K,boolean):NavigableMap<K,V> tailMap(K,boolean):NavigableMap<K,V>",
    "TreeMap<K,V> : NavigableMap": "",
    "Optional<T>": "get():T isPresent():boolean isEmpty():boolean ifPresent(Consumer):void ifPresentOrElse(Consumer,Runnable):void orElse(T):T orElseGet(Supplier):T orElseThrow():T map(Function):Optional filter(Predicate):Optional<T> flatMap(Function):Optional "
      + "+of(T):Optional<T> +ofNullable(T):Optional<T> +empty():Optional<T>",
    "OptionalInt": "getAsInt():int isPresent():boolean orElse(int):int", "OptionalDouble": "getAsDouble():double isPresent():boolean orElse(double):double",
    "Stream<T>": "filter(Predicate):Stream<T> map(Function):Stream mapToInt(ToIntFunction):IntStream mapToLong(ToLongFunction):LongStream mapToDouble(ToDoubleFunction):DoubleStream flatMap(Function):Stream forEach(Consumer):void collect(Collector):Object "
      + "toList():List<T> toArray():Object[] reduce(T,BinaryOperator):T count():long sorted():Stream<T> sorted(Comparator):Stream<T> distinct():Stream<T> limit(long):Stream<T> skip(long):Stream<T> peek(Consumer):Stream<T> "
      + "anyMatch(Predicate):boolean allMatch(Predicate):boolean noneMatch(Predicate):boolean findFirst():Optional<T> findAny():Optional<T> min(Comparator):Optional<T> max(Comparator):Optional<T> boxed():Stream<T> takeWhile(Predicate):Stream<T> dropWhile(Predicate):Stream<T> "
      + "+of(T...):Stream<T> +iterate(T,UnaryOperator):Stream<T> +generate(Supplier):Stream<T> +empty():Stream<T> +concat(Stream,Stream):Stream<T>",
    "IntStream": "sum():int count():long average():OptionalDouble min():OptionalInt max():OptionalInt map(IntUnaryOperator):IntStream filter(IntPredicate):IntStream boxed():Stream<Integer> mapToObj(IntFunction):Stream toArray():int[] forEach(IntConsumer):void "
      + "anyMatch(IntPredicate):boolean allMatch(IntPredicate):boolean noneMatch(IntPredicate):boolean sorted():IntStream distinct():IntStream limit(long):IntStream skip(long):IntStream reduce(int,IntBinaryOperator):int asLongStream():LongStream "
      + "+range(int,int):IntStream +rangeClosed(int,int):IntStream +of(int...):IntStream +iterate(int,IntUnaryOperator):IntStream",
    "LongStream": "sum():long count():long boxed():Stream<Long> toArray():long[] +range(long,long):LongStream +rangeClosed(long,long):LongStream",
    "DoubleStream": "sum():double average():OptionalDouble boxed():Stream<Double> toArray():double[]",
    "Collectors": "+toList():Collector +toSet():Collector +toMap(Function,Function):Collector +joining():Collector +joining(CharSequence):Collector +groupingBy(Function):Collector +partitioningBy(Predicate):Collector +counting():Collector +summingInt(ToIntFunction):Collector "
      + "+averagingInt(ToIntFunction):Collector +mapping(Function,Collector):Collector +toCollection(Supplier):Collector +reducing(T,BinaryOperator):Collector +minBy(Comparator):Collector +maxBy(Comparator):Collector",
    "Arrays": "+toString(Object):String +deepToString(Object[]):String +sort(Object):void +sort(Object,int,int):void +sort(T[],Comparator):void +fill(Object,Object):void +asList(T...):List<T> +copyOf(Object,int):Object +copyOfRange(Object,int,int):Object "
      + "+equals(Object,Object):boolean +deepEquals(Object[],Object[]):boolean +hashCode(Object):int +binarySearch(Object,Object):int +stream(T[]):Stream<T> +setAll(Object,IntFunction):void +asList:List",
    "Collections": "+sort(List):void +sort(List,Comparator):void +reverse(List):void +shuffle(List):void +swap(List,int,int):void +max(Collection):Object +min(Collection):Object +unmodifiableList(List):List +unmodifiableSet(Set):Set +unmodifiableMap(Map):Map "
      + "+synchronizedList(List):List +synchronizedMap(Map):Map +emptyList():List +emptyMap():Map +emptySet():Set +singletonList(T):List<T> +singleton(T):Set<T> +nCopies(int,T):List<T> +frequency(Collection,Object):int +reverseOrder():Comparator "
      + "+binarySearch(List,Object):int +addAll(Collection,T...):boolean +fill(List,Object):void +rotate(List,int):void +disjoint(Collection,Collection):boolean",
    "Comparator<T>": "compare(T,T):int reversed():Comparator<T> thenComparing(Comparator):Comparator<T> thenComparingInt(ToIntFunction):Comparator<T> thenComparingDouble(ToDoubleFunction):Comparator<T> thenComparingLong(ToLongFunction):Comparator<T> "
      + "+comparing(Function):Comparator +comparingInt(ToIntFunction):Comparator +comparingDouble(ToDoubleFunction):Comparator +comparingLong(ToLongFunction):Comparator +naturalOrder():Comparator +reverseOrder():Comparator +nullsFirst(Comparator):Comparator +nullsLast(Comparator):Comparator",
    "Runnable": "run():void", "Callable<V>": "call():V", "Supplier<T>": "get():T", "Consumer<T>": "accept(T):void andThen(Consumer):Consumer<T>", "BiConsumer<T,U>": "accept(T,U):void",
    "Function<T,R>": "apply(T):R andThen(Function):Function compose(Function):Function +identity():Function", "BiFunction<T,U,R>": "apply(T,U):R andThen(Function):BiFunction", "UnaryOperator<T> : Function": "+identity():UnaryOperator", "BinaryOperator<T> : BiFunction": "",
    "Predicate<T>": "test(T):boolean and(Predicate):Predicate<T> or(Predicate):Predicate<T> negate():Predicate<T> +not(Predicate):Predicate +isEqual(Object):Predicate",
    "LocalDate : Comparable": "getYear():int getMonthValue():int getDayOfMonth():int getDayOfWeek():DayOfWeek plusDays(long):LocalDate minusDays(long):LocalDate plusMonths(long):LocalDate plusWeeks(long):LocalDate plusYears(long):LocalDate isBefore(LocalDate):boolean isAfter(LocalDate):boolean isEqual(LocalDate):boolean "
      + "atStartOfDay():LocalDateTime lengthOfMonth():int isLeapYear():boolean format(DateTimeFormatter):String toEpochDay():long +now():LocalDate +of(int,int,int):LocalDate +parse(CharSequence):LocalDate",
    "LocalDateTime : Comparable": "getYear():int getMonthValue():int getDayOfMonth():int getHour():int getMinute():int getSecond():int plusDays(long):LocalDateTime plusHours(long):LocalDateTime plusMinutes(long):LocalDateTime plusSeconds(long):LocalDateTime minusDays(long):LocalDateTime "
      + "minusHours(long):LocalDateTime minusMinutes(long):LocalDateTime isBefore(LocalDateTime):boolean isAfter(LocalDateTime):boolean isEqual(LocalDateTime):boolean toLocalDate():LocalDate toLocalTime():LocalTime format(DateTimeFormatter):String withHour(int):LocalDateTime withMinute(int):LocalDateTime "
      + "+now():LocalDateTime +of(int,int,int,int,int):LocalDateTime +parse(CharSequence):LocalDateTime",
    "LocalTime : Comparable": "getHour():int getMinute():int getSecond():int plusHours(long):LocalTime plusMinutes(long):LocalTime isBefore(LocalTime):boolean isAfter(LocalTime):boolean +now():LocalTime +of(int,int):LocalTime +parse(CharSequence):LocalTime",
    "Instant : Comparable": "toEpochMilli():long getEpochSecond():long plusSeconds(long):Instant plusMillis(long):Instant minusSeconds(long):Instant isBefore(Instant):boolean isAfter(Instant):boolean +now():Instant +ofEpochMilli(long):Instant +ofEpochSecond(long):Instant",
    "Duration : Comparable": "toMillis():long toSeconds():long toMinutes():long toHours():long toDays():long plus(Duration):Duration minus(Duration):Duration isNegative():boolean +between(Temporal,Temporal):Duration +ofSeconds(long):Duration +ofMinutes(long):Duration +ofMillis(long):Duration +ofHours(long):Duration +ofDays(long):Duration",
    "DateTimeFormatter": "format(TemporalAccessor):String +ofPattern(String):DateTimeFormatter +ISO_LOCAL_DATE:DateTimeFormatter +ISO_LOCAL_DATE_TIME:DateTimeFormatter",
    "BitSet": "set(int):void set(int,boolean):void get(int):boolean clear(int):void clear():void flip(int):void cardinality():int nextSetBit(int):int nextClearBit(int):int length():int size():int isEmpty():boolean and(BitSet):void or(BitSet):void xor(BitSet):void",
    "Pattern": "matcher(CharSequence):Matcher pattern():String split(CharSequence):String[] +compile(String):Pattern +matches(String,CharSequence):boolean +quote(String):String",
    "Matcher": "matches():boolean find():boolean group():String group(int):String groupCount():int start():int end():int replaceAll(String):String lookingAt():boolean reset():Matcher",
    "File": "exists():boolean getName():String getPath():String isDirectory():boolean length():long delete():boolean listFiles():File[] mkdir():boolean",
    "Files": "+readAllLines(Path):List<String> +readString(Path):String +writeString(Path,CharSequence):Path +exists(Path):boolean +lines(Path):Stream<String> +write(Path,byte[]):Path +delete(Path):void +list(Path):Stream<Path>",
    "Path": "getFileName():Path getParent():Path resolve(String):Path toString():String toFile():File toAbsolutePath():Path +of(String):Path",
    "Paths": "+get(String):Path",
  };

  const PY = {
    "object": "__init__(self):None __str__(self):str __repr__(self):str __eq__(self,other):bool __hash__(self):int",
    "str": "capitalize():str casefold():str center(width):str count(sub):int encode():bytes endswith(suffix):bool expandtabs():str find(sub):int format(*args):str format_map(mapping):str index(sub):int isalnum():bool isalpha():bool isascii():bool isdecimal():bool "
      + "isdigit():bool isidentifier():bool islower():bool isnumeric():bool isprintable():bool isspace():bool istitle():bool isupper():bool join(iterable):str ljust(width):str lower():str lstrip():str partition(sep):tuple<str,str,str> removeprefix(prefix):str removesuffix(suffix):str "
      + "replace(old,new):str rfind(sub):int rindex(sub):int rjust(width):str rpartition(sep):tuple<str,str,str> rsplit(sep):list<str> rstrip():str split(sep):list<str> splitlines():list<str> startswith(prefix):bool strip():str swapcase():str title():str translate(table):str upper():str zfill(width):str +maketrans(x):dict",
    "bytes": "decode():str hex():str count(sub):int find(sub):int join(iterable):bytes split(sep):list<bytes> startswith(prefix):bool endswith(suffix):bool strip():bytes replace(old,new):bytes upper():bytes lower():bytes",
    "list<T>": "append(x):None clear():None copy():list<T> count(x):int extend(iterable):None index(x):int insert(i,x):None pop():T pop(i):T remove(x):None reverse():None sort(key=None,reverse=False):None",
    "tuple<T>": "count(x):int index(x):int",
    "set<T>": "add(x):None clear():None copy():set<T> difference(*others):set<T> difference_update(*others):None discard(x):None intersection(*others):set<T> intersection_update(*others):None isdisjoint(other):bool issubset(other):bool issuperset(other):bool "
      + "pop():T remove(x):None symmetric_difference(other):set<T> symmetric_difference_update(other):None union(*others):set<T> update(*others):None",
    "frozenset<T> : set": "",
    "dict<K,V>": "clear():None copy():dict<K,V> get(key,default=None):V items():list<tuple<K,V>> keys():list<K> pop(key):V popitem():tuple<K,V> setdefault(key,default=None):V update(other):None values():list<V> +fromkeys(iterable,value=None):dict",
    "defaultdict<K,V> : dict": "default_factory:object", "OrderedDict<K,V> : dict": "move_to_end(key):None popitem(last=True):tuple<K,V>",
    "Counter<T>": "most_common(n=None):list<tuple<T,int>> elements():list<T> subtract(iterable):None total():int update(iterable):None clear():None copy():Counter<T> items():list<tuple<T,int>> keys():list<T> values():list<int> get(key,default=None):int pop(key):int",
    "deque<T>": "append(x):None appendleft(x):None clear():None copy():deque<T> count(x):int extend(iterable):None extendleft(iterable):None index(x):int insert(i,x):None pop():T popleft():T remove(x):None reverse():None rotate(n=1):None maxlen:int",
    "int": "bit_length():int bit_count():int conjugate():int to_bytes(length,byteorder):bytes as_integer_ratio():tuple<int,int> real:int imag:int numerator:int denominator:int +from_bytes(bytes,byteorder):int",
    "float": "is_integer():bool hex():str as_integer_ratio():tuple<int,int> conjugate():float real:float imag:float +fromhex(s):float",
    "bool : int": "",
    "ListNode": "val:int next:ListNode", "TreeNode": "val:int left:TreeNode right:TreeNode",
    "math": "+sqrt(x):float +pow(x,y):float +floor(x):int +ceil(x):int +trunc(x):int +fabs(x):float +factorial(n):int +gcd(*ints):int +lcm(*ints):int +isqrt(n):int +log(x,base=e):float +log2(x):float +log10(x):float +exp(x):float +sin(x):float +cos(x):float +tan(x):float "
      + "+asin(x):float +acos(x):float +atan(x):float +atan2(y,x):float +hypot(*coords):float +degrees(x):float +radians(x):float +comb(n,k):int +perm(n,k):int +prod(iterable):int +fsum(iterable):float +isclose(a,b):bool +isnan(x):bool +isinf(x):bool +copysign(x,y):float +fmod(x,y):float +modf(x):tuple<float,float> "
      + "+pi:float +e:float +tau:float +inf:float +nan:float",
    "random": "+random():float +randint(a,b):int +randrange(start,stop=None,step=1):int +choice(seq):object +choices(population,k=1):list +sample(population,k):list +shuffle(x):None +uniform(a,b):float +seed(a=None):None +gauss(mu,sigma):float",
    "re": "+compile(pattern):Pattern +match(pattern,string):Match +search(pattern,string):Match +fullmatch(pattern,string):Match +findall(pattern,string):list<str> +finditer(pattern,string):list<Match> +sub(pattern,repl,string):str +split(pattern,string):list<str> +escape(pattern):str "
      + "+IGNORECASE:int +MULTILINE:int +DOTALL:int +VERBOSE:int +I:int +M:int +S:int",
    "Pattern": "match(string):Match search(string):Match fullmatch(string):Match findall(string):list<str> finditer(string):list<Match> sub(repl,string):str split(string):list<str> pattern:str",
    "Match": "group(*groups):str groups():tuple<str> groupdict():dict<str,str> start(group=0):int end(group=0):int span(group=0):tuple<int,int>",
    "string": "+ascii_letters:str +ascii_lowercase:str +ascii_uppercase:str +digits:str +hexdigits:str +punctuation:str +whitespace:str +printable:str +capwords(s):str",
    "itertools": "+accumulate(iterable):list +chain(*iterables):list +combinations(iterable,r):list +combinations_with_replacement(iterable,r):list +compress(data,selectors):list +count(start=0):list +cycle(iterable):list +dropwhile(pred,iterable):list +groupby(iterable,key=None):list "
      + "+islice(iterable,stop):list +pairwise(iterable):list +permutations(iterable,r=None):list +product(*iterables):list +repeat(object,times=None):list +starmap(function,iterable):list +takewhile(pred,iterable):list +tee(iterable,n=2):tuple +zip_longest(*iterables):list",
    "functools": "+reduce(function,iterable):object +lru_cache(maxsize=128):object +cache(f):object +partial(func,*args):object +wraps(wrapped):object +cmp_to_key(mycmp):object +total_ordering(cls):object +cached_property(f):object",
    "heapq": "+heappush(heap,item):None +heappop(heap):object +heapify(x):None +heappushpop(heap,item):object +heapreplace(heap,item):object +nlargest(n,iterable):list +nsmallest(n,iterable):list +merge(*iterables):list",
    "bisect": "+bisect_left(a,x):int +bisect_right(a,x):int +bisect(a,x):int +insort(a,x):None +insort_left(a,x):None +insort_right(a,x):None",
    "collections": "+deque(iterable=None):deque +Counter(iterable=None):Counter +defaultdict(default_factory=None):defaultdict +OrderedDict():OrderedDict +namedtuple(typename,field_names):object +ChainMap(*maps):object",
    "sys": "+argv:list<str> +maxsize:int +stdin:object +stdout:object +stderr:object +exit(code=0):None +setrecursionlimit(limit):None +getrecursionlimit():int +version:str +platform:str +path:list<str> +getsizeof(obj):int",
    "os": "+getcwd():str +listdir(path='.'):list<str> +path:object +environ:dict<str,str> +getenv(key):str +makedirs(name):None +remove(path):None +rename(src,dst):None +sep:str +linesep:str +cpu_count():int",
    "json": "+dumps(obj,indent=None):str +loads(s):object +dump(obj,fp):None +load(fp):object",
    "time": "+time():float +sleep(secs):None +perf_counter():float +monotonic():float +time_ns():int +strftime(format):str +localtime():object",
    "datetime": "+datetime:object +date:object +timedelta:object +timezone:object",
    "typing": "+List:object +Dict:object +Set:object +Tuple:object +Optional:object +Union:object +Any:object +Callable:object +Iterable:object +Iterator:object +Deque:object +Generator:object +TypeVar(name):object +Generic:object +Protocol:object",
    "abc": "+ABC:object +abstractmethod(f):object", "enum": "+Enum:object +IntEnum:object +auto():object +unique(cls):object", "dataclasses": "+dataclass(cls):object +field(default=None):object +asdict(obj):dict +astuple(obj):tuple",
    "threading": "+Thread(target=None,args=()):object +Lock():object +RLock():object +Event():object +Semaphore(value=1):object +Condition():object +current_thread():object +Timer(interval,function):object",
    "copy": "+copy(x):object +deepcopy(x):object", "operator": "+itemgetter(*items):object +attrgetter(*attrs):object +add(a,b):object +mul(a,b):object +sub(a,b):object",
    "decimal": "+Decimal(value):object +getcontext():object", "fractions": "+Fraction(numerator=0,denominator=1):object", "statistics": "+mean(data):float +median(data):float +mode(data):object +stdev(data):float +variance(data):float",
  };
  const PY_ALIAS = { List: "list", Dict: "dict", Set: "set", FrozenSet: "frozenset", Tuple: "tuple", Deque: "deque", DefaultDict: "defaultdict", Counter: "Counter", OrderedDict: "OrderedDict", Text: "str", String: "str", Sequence: "list", Iterable: "list", Mapping: "dict" };

  const CPP = {
    "string": "append(str):string assign(str):string at(n):char back():char begin():iterator<char> end():iterator<char> c_str():const char* capacity():size_t clear():void compare(str):int copy(s,n):size_t data():const char* empty():bool erase(pos,len):string "
      + "find(str):size_t find_first_of(chars):size_t find_first_not_of(chars):size_t find_last_of(chars):size_t front():char insert(pos,str):string length():size_t pop_back():void push_back(c):void rbegin():iterator<char> rend():iterator<char> replace(pos,len,str):string "
      + "reserve(n):void resize(n):void rfind(str):size_t shrink_to_fit():void size():size_t substr(pos,len):string swap(other):void starts_with(prefix):bool ends_with(suffix):bool +npos:size_t",
    "vector<T>": "assign(n,val):void at(n):T back():T begin():iterator<T> end():iterator<T> rbegin():iterator<T> rend():iterator<T> capacity():size_t clear():void data():T* emplace(pos,args):iterator<T> emplace_back(args):T empty():bool erase(pos):iterator<T> front():T "
      + "insert(pos,val):iterator<T> pop_back():void push_back(val):void reserve(n):void resize(n):void shrink_to_fit():void size():size_t swap(other):void",
    "array<T> : vector": "fill(val):void", "deque<T> : vector": "emplace_front(args):T pop_front():void push_front(val):void",
    "list<T> : deque": "merge(other):void remove(val):void remove_if(pred):void reverse():void sort():void splice(pos,other):void unique():void",
    "forward_list<T>": "front():T push_front(val):void pop_front():void begin():iterator<T> end():iterator<T> empty():bool clear():void insert_after(pos,val):iterator<T> erase_after(pos):iterator<T> remove(val):void reverse():void sort():void",
    "set<T>": "begin():iterator<T> end():iterator<T> rbegin():iterator<T> rend():iterator<T> clear():void count(key):size_t emplace(args):pair<iterator<T>,bool> empty():bool equal_range(key):pair<iterator<T>,iterator<T>> erase(key):size_t find(key):iterator<T> insert(val):pair<iterator<T>,bool> "
      + "lower_bound(key):iterator<T> upper_bound(key):iterator<T> size():size_t swap(other):void contains(key):bool",
    "unordered_set<T> : set": "bucket_count():size_t reserve(n):void load_factor():float", "multiset<T> : set": "",
    "map<K,V>": "at(key):V begin():map_iterator<K,V> end():map_iterator<K,V> rbegin():map_iterator<K,V> rend():map_iterator<K,V> clear():void count(key):size_t emplace(args):pair<map_iterator<K,V>,bool> empty():bool erase(key):size_t find(key):map_iterator<K,V> insert(pair):pair<map_iterator<K,V>,bool> "
      + "lower_bound(key):map_iterator<K,V> upper_bound(key):map_iterator<K,V> size():size_t swap(other):void contains(key):bool try_emplace(key,args):pair<map_iterator<K,V>,bool> insert_or_assign(key,val):pair<map_iterator<K,V>,bool> extract(key):pair<K,V>",
    "unordered_map<K,V> : map": "bucket_count():size_t reserve(n):void load_factor():float", "multimap<K,V> : map": "",
    "stack<T>": "empty():bool emplace(args):void pop():void push(val):void size():size_t swap(other):void top():T",
    "queue<T>": "back():T emplace(args):void empty():bool front():T pop():void push(val):void size():size_t swap(other):void",
    "priority_queue<T> : stack": "",
    "pair<A,B>": "first:A second:B swap(other):void", "tuple<A,B>": "swap(other):void",
    "optional<T>": "has_value():bool value():T value_or(def):T reset():void emplace(args):T operator bool:bool",
    "shared_ptr<T>": "get():T* reset():void use_count():long unique():bool swap(other):void", "unique_ptr<T>": "get():T* release():T* reset():void swap(other):void", "weak_ptr<T>": "lock():shared_ptr<T> expired():bool use_count():long reset():void",
    "bitset<T>": "all():bool any():bool none():bool count():size_t flip():bitset reset():bitset set():bitset size():size_t test(pos):bool to_string():string to_ulong():unsigned long to_ullong():unsigned long long",
    "iterator<T>": "", "map_iterator<K,V>": "",
    "ostream": "flush():ostream put(c):ostream write(s,n):ostream precision(n):int width(n):int fill(c):char setf(flags):int",
    "istream": "get():int getline(s,n):istream ignore(n):istream peek():int read(s,n):istream eof():bool fail():bool good():bool clear():void gcount():size_t putback(c):istream",
    "ifstream : istream": "open(name):void close():void is_open():bool", "ofstream : ostream": "open(name):void close():void is_open():bool", "stringstream : istream, ostream": "str():string str(s):void", "istringstream : istream": "str():string", "ostringstream : ostream": "str():string",
    "thread": "join():void detach():void joinable():bool get_id():id +hardware_concurrency():unsigned", "mutex": "lock():void unlock():void try_lock():bool", "atomic<T>": "load():T store(val):void fetch_add(val):T fetch_sub(val):T exchange(val):T compare_exchange_strong(expected,desired):bool",
    "chrono": "",
  };
  const CPP_ALIAS = { "string_view": "string", "wstring": "string", "basic_string": "string", "span": "vector", "valarray": "vector", "cout": "ostream", "cerr": "ostream", "clog": "ostream", "cin": "istream" };
  // names after `std::` (and, for the functions, usable on their own): [name, kind, signature]
  const CPP_NAMES = (
    "string vector array deque list forward_list set unordered_set multiset map unordered_map multimap stack queue priority_queue pair tuple optional variant any bitset shared_ptr unique_ptr weak_ptr function thread mutex lock_guard unique_lock condition_variable atomic "
    + "ostream istream ifstream ofstream stringstream istringstream ostringstream string_view size_t int64_t uint64_t int32_t uint32_t int8_t uint8_t ptrdiff_t nullptr_t "
    + "cout:ostream cin:istream cerr:ostream endl:manipulator ends:manipulator flush:manipulator ws:manipulator npos:size_t nullopt:optional"
  ).split(" ").map((s) => s.split(":"));
  const CPP_FUNCS = {
    sort: "(first,last):void", stable_sort: "(first,last):void", reverse: "(first,last):void", min: "(a,b):T", max: "(a,b):T", minmax: "(a,b):pair", min_element: "(first,last):iterator", max_element: "(first,last):iterator", swap: "(a,b):void", find: "(first,last,val):iterator", find_if: "(first,last,pred):iterator",
    count: "(first,last,val):size_t", count_if: "(first,last,pred):size_t", accumulate: "(first,last,init):T", iota: "(first,last,val):void", fill: "(first,last,val):void", copy: "(first,last,out):iterator", unique: "(first,last):iterator", lower_bound: "(first,last,val):iterator", upper_bound: "(first,last,val):iterator",
    binary_search: "(first,last,val):bool", next_permutation: "(first,last):bool", prev_permutation: "(first,last):bool", rotate: "(first,mid,last):iterator", remove: "(first,last,val):iterator", remove_if: "(first,last,pred):iterator", transform: "(first,last,out,op):iterator", for_each: "(first,last,fn):fn",
    all_of: "(first,last,pred):bool", any_of: "(first,last,pred):bool", none_of: "(first,last,pred):bool", partial_sum: "(first,last,out):iterator", adjacent_find: "(first,last):iterator", is_sorted: "(first,last):bool", nth_element: "(first,nth,last):void", shuffle: "(first,last,rng):void",
    to_string: "(val):string", stoi: "(str):int", stol: "(str):long", stoll: "(str):long long", stoul: "(str):unsigned long", stod: "(str):double", stof: "(str):float", abs: "(x):T", pow: "(x,y):double", sqrt: "(x):double", floor: "(x):double", ceil: "(x):double", round: "(x):double", gcd: "(a,b):T", lcm: "(a,b):T",
    make_pair: "(a,b):pair", make_tuple: "(args):tuple", make_shared: "<T>(args):shared_ptr<T>", make_unique: "<T>(args):unique_ptr<T>", move: "(x):T&&", forward: "<T>(x):T&&", getline: "(istream,str):istream", tie: "(args):tuple", swap_ranges: "(first1,last1,first2):iterator", size: "(c):size_t", begin: "(c):iterator", end: "(c):iterator",
    isdigit: "(c):int", isalpha: "(c):int", isalnum: "(c):int", isupper: "(c):int", islower: "(c):int", isspace: "(c):int", toupper: "(c):int", tolower: "(c):int", ref: "(x):reference_wrapper", this_thread: "", numeric_limits: "<T>",
  };
  const C_FUNCS = {
    printf: "(const char* format, ...):int", scanf: "(const char* format, ...):int", sprintf: "(char* buf, const char* format, ...):int", snprintf: "(char* buf, size_t n, const char* format, ...):int", fprintf: "(FILE* f, const char* format, ...):int", puts: "(const char* s):int", putchar: "(int c):int", getchar: "():int",
    fopen: "(const char* path, const char* mode):FILE*", fclose: "(FILE* f):int", fgets: "(char* buf, int n, FILE* f):char*", fputs: "(const char* s, FILE* f):int", fread: "(void* p, size_t size, size_t n, FILE* f):size_t", fwrite: "(const void* p, size_t size, size_t n, FILE* f):size_t", fscanf: "(FILE* f, const char* format, ...):int", feof: "(FILE* f):int",
    strlen: "(const char* s):size_t", strcpy: "(char* dst, const char* src):char*", strncpy: "(char* dst, const char* src, size_t n):char*", strcat: "(char* dst, const char* src):char*", strncat: "(char* dst, const char* src, size_t n):char*", strcmp: "(const char* a, const char* b):int", strncmp: "(const char* a, const char* b, size_t n):int",
    strchr: "(const char* s, int c):char*", strrchr: "(const char* s, int c):char*", strstr: "(const char* hay, const char* needle):char*", strdup: "(const char* s):char*", strtok: "(char* s, const char* delim):char*", memset: "(void* p, int c, size_t n):void*", memcpy: "(void* dst, const void* src, size_t n):void*", memmove: "(void* dst, const void* src, size_t n):void*", memcmp: "(const void* a, const void* b, size_t n):int",
    malloc: "(size_t n):void*", calloc: "(size_t n, size_t size):void*", realloc: "(void* p, size_t n):void*", free: "(void* p):void", exit: "(int code):void", abs: "(int x):int", atoi: "(const char* s):int", atol: "(const char* s):long", atof: "(const char* s):double", strtol: "(const char* s, char** end, int base):long", rand: "():int", srand: "(unsigned seed):void",
    qsort: "(void* base, size_t n, size_t size, int (*cmp)(const void*, const void*)):void", bsearch: "(const void* key, const void* base, size_t n, size_t size, cmp):void*", sqrt: "(double x):double", pow: "(double x, double y):double", floor: "(double x):double", ceil: "(double x):double", fabs: "(double x):double", log: "(double x):double", sin: "(double x):double", cos: "(double x):double",
    isdigit: "(int c):int", isalpha: "(int c):int", isalnum: "(int c):int", isupper: "(int c):int", islower: "(int c):int", isspace: "(int c):int", toupper: "(int c):int", tolower: "(int c):int", time: "(time_t* t):time_t", clock: "():clock_t", assert: "(expr):void",
  };
  const C_NAMES = "FILE size_t int8_t int16_t int32_t int64_t uint8_t uint16_t uint32_t uint64_t NULL EOF stdin stdout stderr INT_MAX INT_MIN LONG_MAX LONG_MIN UINT_MAX CHAR_BIT RAND_MAX bool true false".split(" ");

  // ------------------------------------------------------------------ reading the tables

  const splitTop = (s) => { const out = []; let d = 0, cur = ""; for (const ch of s) { if (ch === "<" || ch === "(") d++; else if (ch === ">" || ch === ")") d--; if (ch === "," && d === 0) { out.push(cur.trim()); cur = ""; } else cur += ch; } if (cur.trim()) out.push(cur.trim()); return out; };
  const RAW = { java: JAVA, python: PY, cpp: CPP };
  const parsed = {};
  function table(lang) {
    if (parsed[lang]) return parsed[lang];
    const out = new Map();
    for (const [key, body] of Object.entries(RAW[lang === "c" ? "cpp" : lang] || {})) {
      const m = /^([\w$.]+)(?:<([^>]*)>)?\s*(?::\s*(.*))?$/.exec(key.trim());
      const name = m[1].split(".").pop(), members = new Map();
      for (const tok of body.split(/\s+(?=\+?[\w$.]+\s*[(:]|\+?[\w$.]+\s*$)/).map((t) => t.trim()).filter(Boolean)) {
        const t = /^(\+?)([\w$.]+)(?:\(([^)]*)\))?(?:\s*:\s*(.+))?$/.exec(tok);
        if (!t) continue;
        const field = t[3] === undefined;
        const prior = members.get(t[2]);
        const entry = { name: t[2], static: !!t[1], field, params: t[3] === undefined ? "" : t[3], ret: (t[4] || "").trim() };
        if (!prior || (prior.field && !field) || (field === prior.field && entry.params.length < prior.params.length && false)) members.set(t[2], entry);  // the first signature of an overloaded method is shown
      }
      out.set(name, { name, params: m[2] ? m[2].split(",").map((s) => s.trim()) : [], ext: m[3] ? splitTop(m[3]).map((s) => s.replace(/<.*$/, "")) : [], members });
    }
    parsed[lang] = out;
    return out;
  }
  const norm = (lang, base) => (lang === "python" ? PY_ALIAS[base] || base : lang === "cpp" || lang === "c" ? CPP_ALIAS[base] || base : base);
  const find = (lang, base) => table(lang).get(norm(lang, base)) || null;

  // all members of a library type, its parents' included, as a Map name -> member (a child's own come first)
  function members(lang, base) {
    const t = find(lang, base);
    if (!t) return null;
    const out = new Map(t.members), seen = new Set([t.name]), queue = [...t.ext];
    while (queue.length) {
      const p = find(lang, queue.shift());
      if (!p || seen.has(p.name)) continue;
      seen.add(p.name);
      for (const [k, v] of p.members) if (!out.has(k)) out.set(k, v);
      queue.push(...p.ext);
    }
    if (lang === "java" && base !== "Object") for (const [k, v] of find(lang, "Object").members) if (!out.has(k)) out.set(k, v);
    return out;
  }
  const paramsOf = (lang, base) => (find(lang, base) || { params: [] }).params;

  // what the member `seg` of a value of type t has as its type, with the type's arguments put in place of E, K, V, T
  function step(lang, t, seg, parse) {
    if (!t) return null;
    if (t.dims > 0) {
      if (seg.name === "length" && !seg.call) return { base: "int", args: [], dims: 0 };
      return seg.name === "clone" ? t : null;
    }
    const all = members(lang, t.base);
    const m = all && all.get(seg.name);
    if (!m || !m.ret) return null;
    const names = paramsOf(lang, t.base);
    const fill = (x) => {
      if (!x) return null;
      const i = names.indexOf(x.base);
      if (i >= 0 && !x.args.length) return t.args[i] ? { ...t.args[i] } : null;
      return { ...x, args: x.args.map(fill).filter(Boolean) };
    };
    return fill(parse(m.ret.replace(/^const\s+/, ""), lang));
  }

  const names = (lang) => ({ types: [...table(lang).keys()], functions: lang === "cpp" ? CPP_FUNCS : lang === "c" ? C_FUNCS : {}, std: CPP_NAMES, cNames: C_NAMES });
  const api = { find, members, step, names, paramsOf, table, CPP_FUNCS, C_FUNCS, CPP_NAMES, C_NAMES, splitTop };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Stdlib = api;
})(typeof window !== "undefined" ? window : globalThis);
