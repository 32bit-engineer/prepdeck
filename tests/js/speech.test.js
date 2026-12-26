// What a voice call decides from words: how a reply is said, when your turn ends, what is only its echo, which voice is used. Run with  node tests/js/speech.test.js
const assert = require("node:assert/strict");
const source = require("node:fs").readFileSync(require("node:path").join(__dirname, "../../ui/assets/voice-text.js"), "utf8");
const { aloud, sentences, phrases, ready, patience, unecho, saidSince, mood, english, natural } = new Function(`${source}\nreturn voiceText;`)();

assert.deepEqual(sentences(aloud("Good start. Is it O(n)? Try 3.5 next!")), ["Good start.", "Is it O of n?", "Try 3.5 next!"]);
assert.deepEqual(sentences(aloud("**Think about**\n- the empty input\n- duplicates")), ["Think about.", "the empty input.", "duplicates"]);
for (const [written, said] of [
  ["That is O(n log n) time.", "That is O of n log n time."], ["O(n^2) or O(n²)?", "O of n squared or O of n squared?"], ["O(V + E)", "O of V plus E"], ["O(2^n)", "O of 2 to the power of n"], ["O(m * n)", "O of m times n"], ["O(log(n))", "O of log n"],
  ["What does `twoSum(nums, target)` return?", "What does two sum of nums, target return?"], ["Look at `nums[i]`.", "Look at nums at i."], ["Call `map.get()` once.", "Call map dot get once."], ["`left <= right`", "left is at most right"],
  ["`i != j && x == 0`", "i is not equal to j and x equals 0"], ["A `List<Integer>` works", "A List of Integer works"], ["Your max_len and twoSum", "Your max len and two sum"],
  ["Use a map, e.g. a HashMap.", "Use a map, for example, a HashMap."], ["Array vs. list", "Array versus list"], ["Up to 10^5 items", "Up to 10 to the power of 5 items"], ["Up to 1e5", "Up to 10 to the power of 5"], ["3-4 minutes, ~50ms", "3 to 4 minutes, about 50 milliseconds"],
  ["A pause — then more", "A pause, then more"], ["Nice 🎉 work", "Nice work"], ["See [the docs](https://x.y/z) or https://a.b/c.", "See the docs or the link."], ["An *important* and _subtle_ point", "An important and subtle point"],
  ["Like this:\n```java\nint x = 1;\n```\nSee?", "Like this: I've put an example in the chat. See?"], ["| a | b |\n|---|---|\n| 1 | 2 |", "a, b. 1, 2"], ["Don't stop. It's 2026-12-25, 100,000 users, 50%.", "Don't stop. It's 2026-12-25, 100,000 users, 50%."],
]) assert.equal(aloud(written), said);

// pieces for the browser's voice
assert.deepEqual(phrases("Okay. That works. Why?", false).map((p) => p.text), ["Okay.", "That works.", "Why?"]);
assert.deepEqual(phrases("Okay. That works. Why?", true).map((p) => p.text), ["Okay. That works. Why?"]);
const long = phrases("word, ".repeat(100), true);
assert.ok(long.every((p) => p.text.length <= 200) && long.map((p) => p.text).join(" ").split("word").length === 101, "a long text is cut, and nothing of it is lost");
const [ok, , ask] = phrases("Okay. That is a fair point to make. Why?", false);
assert.ok(ask.gap > ok.gap && ask.pitch > ok.pitch, "a question lifts and leaves room for the answer");

// how much of a reply can be said while it is still being written
const now = { first: true, dry: true, done: false };
assert.equal(ready("Okay, that ma", now), 0);
assert.equal(ready("Okay, that makes sense. Now", now), "Okay, that makes sense. ".length);
assert.equal(ready("Use a set, e.g. the", now), 0);
assert.equal(ready("If you keep every number you have already seen in a map, then you can look each one", now), "If you keep every number you have already seen in a map, ".length);
assert.equal(ready("What next? And", { ...now, first: false, dry: false }), 0);  // still talking: wait for a longer piece
assert.equal(ready("What next? And", { ...now, first: false }), "What next? ".length);  // about to fall silent
assert.equal(ready("Like this. ```java\nint x. y", now), "Like this. ".length);  // never half a code block
assert.equal(ready("rest", { ...now, done: true }), 4);

// how long a silence ends your turn
for (const t of ["I would use a hash map and.", "So the window is, um...", "First I sort it, then", "Let me think.", "Yes, but the", "I would use the", "So basically I'm going to"]) assert.equal(patience(t), 5000, t);
for (const t of ["Is that the right idea?", "What is it for?", "Yes", "Yes, sure.", "Yes, I think so.", "I'm done.", "Okay that's it"]) assert.equal(patience(t), 900, t);
for (const t of ["I would use a hash map.", "It is O of n.", "I think so, at least I hope so."]) assert.equal(patience(t), 1500, t);
for (const t of ["hash map", "I would use a hash map", "A map."]) assert.equal(patience(t), 2500, t);

// its own voice, picked up by the microphone
const said = "Good start. What is the time complexity of your approach?";
for (const t of ["good start what is the time complexity", "what is the thyme complexity of your approach", "approach"]) assert.equal(unecho(t, said), "", t);
assert.equal(unecho("what is the time complexity of your approach it is linear I think", said), "it is linear I think");
assert.equal(unecho("wait I want to change my answer", said), "wait I want to change my answer");
assert.equal(unecho("complexity of your approach wait", said), "wait");
assert.equal(unecho("It's O(n).", ""), "It's O(n).");
// only what was said while the recording ran counts: an answer in the interviewer's own words stays whole
const lines = [{ text: "I have read the problem", until: 1000 }, { text: "Can the input be empty", until: 0 }];
assert.equal(saidSince(lines, 1500), "Can the input be empty");
assert.equal(saidSince(lines, 600, true), "read the problem Can the input be empty");  // 0.4 s of the first line: its last words
assert.equal(saidSince(lines, -9000, true), saidSince(lines, -9000));
assert.equal(saidSince(lines, 900), "I have read the problem Can the input be empty");
assert.equal(unecho("Hi. I have read the problem. What about duplicates?", saidSince(lines.slice(0, 1), 1500)), "Hi. I have read the problem. What about duplicates?");

// how it feels, from its own words
for (const [said, feels] of [
  ["Hi, I'm Mica.", "happy"], ["Well done, that works.", "happy"], ["That's a great idea.", "happy"], ["Great. What about duplicates?", "happy"],
  ["I’m sorry to hear that.", "sad"], ["Sorry, I did not catch that.", "calm"], ["Sorry about that. Where were we?", "calm"], ["Unfortunately we are out of time.", "sad"], ["Unfortunately not. Great, let's go on.", "happy"], ["Thanks. That sounds really tough.", "sad"],
  ["", "calm"], ["What is the time complexity?", "calm"], ["Is it greater than ten?", "calm"], ["That is not a great idea.", "calm"], ["This is a hard problem.", "calm"], ["Take the happy path first.", "calm"], ["Is nine a perfect square?", "calm"], ["Which one is this?", "calm"],
]) assert.equal(mood(said), feels, said);

// the best voice first
const v = (name, lang = "en-US", localService = true) => ({ name, lang, localService });
const order = (...all) => english(all, "en-US").map((x) => x.name);
assert.deepEqual(order(v("Fred"), v("Samantha"), v("Google US English", "en-US", false), v("Ava (Premium)"), v("Zoe (Enhanced)"), v("Thomas", "fr-FR")), ["Ava (Premium)", "Zoe (Enhanced)", "Google US English", "Samantha"]);
assert.deepEqual(order(v("Microsoft David - English (United States)"), v("Microsoft Ana Online (Natural) - English (United States)", "en-US", false), v("Microsoft Aria Online (Natural) - English (United States)", "en-US", false), v("Microsoft AvaMultilingual Online (Natural) - English (United States)", "en-US", false)),
  ["Microsoft AvaMultilingual Online (Natural) - English (United States)", "Microsoft Aria Online (Natural) - English (United States)", "Microsoft David - English (United States)"]);
assert.equal(english([v("Daniel", "en-GB"), v("Rishi", "en-IN")], "en-IN")[0].name, "Rishi");  // of equal voices, the one from where you are
assert.ok(natural(v("Ava (Premium)")) && !natural(v("Samantha")));
console.log("speech: all passed");
