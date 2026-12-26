// What a voice call decides from words alone: how a reply is said, how it is cut into pieces, when your turn is over, which words are its own echo,
// and which voice sounds best. No page and no sound in here, so tests/js/speech.test.js can check all of it.
const voiceText = (() => {
  // ---------- a written reply as it is said ----------
  const POWER = (n) => ({ 2: "squared", 3: "cubed", "²": "squared", "³": "cubed" })[n] || `to the power of ${n}`;
  const maths = (t) => t
    .replace(/√\s*\(?(\w+)\)?|\bsqrt\((\w+)\)/g, (_, a, b) => `square root of ${a || b}`)
    .replace(/\blog\s*[₂2]\s+/g, "log ").replace(/\blog\^?2\b|\blog²/g, "log squared")
    .replace(/(\w|\))\s*\^\s*\(?(\w+)\)?/g, (_, a, n) => `${a} ${POWER(n)}`).replace(/([a-zA-Z0-9)])([²³])/g, (_, a, n) => `${a} ${POWER(n)}`)
    .replace(/(\w)!/g, "$1 factorial").replace(/\s*[*×·]\s*/g, " times ").replace(/\s*\+\s*/g, " plus ").replace(/\s+[-−]\s+/g, " minus ").replace(/\s*\/\s*/g, " over ").replace(/[|()]/g, " ");
  const SIGNS = [[/\s*(?:===?)\s*/g, " equals "], [/\s*!==?\s*|\s*≠\s*/g, " is not equal to "], [/\s*(?:<=|≤)\s*/g, " is at most "], [/\s*(?:>=|≥)\s*/g, " is at least "], [/\s*(?:[-=]>|→)\s*/g, " to "], [/\s*&&\s*/g, " and "], [/\s*\|\|\s*/g, " or "]];
  const signs = (t) => SIGNS.reduce((s, [from, to]) => s.replace(from, to), t);
  const names = (t) => t  // twoSum, max_len, nums[i], get(), node.next: said the way a person reads them out
    .replace(/\b(\w+)\[([^\][]+)\](?:\[([^\][]+)\])?/g, (_, a, i, j) => `${a} at ${i}${j ? `, ${j}` : ""}`).replace(/\b(\w+)\(\)/g, "$1")
    .replace(/\b[a-z]+(?:[A-Z][a-z0-9]*)+\b/g, (w) => w.replace(/([A-Z][a-z0-9]*)/g, " $1").toLowerCase()).replace(/(\w)_+(?=\w)/g, "$1 ");
  const code = (t) => names(signs(t.replace(/(\w)<([\w, ?]+)>/g, "$1 of $2").replace(/([\w)\]])\.(?=[a-zA-Z])/g, "$1 dot "))
    .replace(/\s*([+*/-])=\s*/g, (_, o) => ` ${{ "+": "plus", "-": "minus", "*": "times", "/": "over" }[o]} equals `).replace(/\+\+/g, " plus plus").replace(/--/g, " minus minus")
    .replace(/\s*%\s*/g, " mod ").replace(/\s+<\s+/g, " is less than ").replace(/\s+>\s+/g, " is greater than ").replace(/\s*=\s*/g, " equals ").replace(/\s+\+\s+/g, " plus ").replace(/\s+-\s+/g, " minus ").replace(/\s+[*]\s+/g, " times "))
    .replace(/(\w)\(([^()]*)\)/g, "$1 of $2").replace(/[{}[\]();"]+/g, " ").replace(/^\/\/\s*/, "");
  const UNIT = { ms: "milliseconds", kb: "kilobytes", mb: "megabytes", gb: "gigabytes", tb: "terabytes", x: "times" };
  function aloud(text) {
    let shown = false;
    return text.replace(/```[\s\S]*?(```|$)/g, () => (shown ? " " : ((shown = true), " I've put an example in the chat. ")))
      .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/https?:\/\/\S*[\w/]/g, "the link")
      .replace(/\b[OΘΩ]\(((?:[^()]|\([^()]*\))*)\)/g, (_, t) => `O of ${maths(t).trim()}`)
      .replace(/`([^`\n]*)`/g, (_, t) => (/^[\w\s+*^²³/-]*\^[\w\s+*^/()-]*$/.test(t) ? maths(t) : code(t)))
      .replace(/^[ \t]*\|?[ \t:|-]+\|[ \t:|-]*\n?/gm, "").replace(/^[ \t]*\|(.*?)\|?[ \t]*$/gm, (_, row) => row.split("|").map((x) => x.trim()).filter(Boolean).join(", "))
      .replace(/^\s*(#+|[-*+>]|\d+[.)])\s+/gm, "")
      .replace(/\be\.g\.,?/gi, "for example,").replace(/\bi\.e\.,?/gi, "that is,").replace(/\bvs\.?(?=\s)/gi, "versus").replace(/\bw\/o\b/gi, "without").replace(/\bw\/(?=\s)/gi, "with").replace(/(\S)\s&\s(?=\S)/g, "$1 and ")
      .replace(/\b1e(\d+)\b/g, "10^$1").replace(/\b(\d+)e(\d+)\b/g, "$1 times 10^$2").replace(/(\w)\^\(?(\w+)\)?/g, (_, a, n) => `${a} ${POWER(n)}`).replace(/([a-zA-Z0-9)])([²³])/g, (_, a, n) => `${a} ${POWER(n)}`)
      .replace(/(^|[\s(])[~≈]\s*(?=\d)/g, "$1about ").replace(/(^|[^\w-])(\d+)\s?[-–]\s?(\d+)(?![\w-])/g, "$1$2 to $3").replace(/(\d)\s?(ms|kb|mb|gb|tb|x)\b/gi, (_, n, u) => `${n} ${UNIT[u.toLowerCase()]}`).replace(/#(?=\d)/g, "number ")
      .replace(/\*\*|__/g, "").replace(/(^|[\s(])[*_](?=\S)|(\S)[*_](?=[\s).,;:!?]|$)/g, "$1$2")
      .replace(/^[\s\S]*$/, (t) => names(signs(t))).replace(/\s*[—–]\s*|\s+-\s+/g, ", ").replace(/[*_~|>#`]+/g, "").replace(/\p{Extended_Pictographic}\uFE0F?/gu, "")
      .replace(/([^.!?:;,\s])[ \t]*\n+/g, "$1. ").replace(/\s+/g, " ").replace(/\s+([.,;:!?])/g, "$1").replace(/,([.,;:!?])/g, "$1").trim();
  }

  // ---------- pieces ----------
  const sentences = (t) => t.split(/(?<=[.!?]["')\]]?)\s+/).filter(Boolean);
  const LONG = 200;  // an online voice of the browser stops in the middle of longer texts
  const clauses = (s) => (s.length <= LONG ? [s] : s.match(/[^]{1,200}[,;:](?=\s)|[^]{1,200}(?=\s|$)|[^]{1,200}/g).map((x) => x.trim()));
  // What the browser's voice is given: one sentence at a time with a breath after it, longer after a question and short after "Okay.".
  // A natural voice phrases by itself and takes a moment to start, so it gets several sentences at once and hardly any extra breath.
  function phrases(text, natural) {
    const parts = sentences(text).flatMap(clauses), out = [];
    for (const part of parts) {
      const last = out.at(-1);
      if (natural && last && last.text.length + part.length < LONG) last.text += " " + part; else out.push({ text: part });
    }
    return out.map(({ text }) => {
      const asks = /\?["')]*$/.test(text), whole = /[.!?]["')]*$/.test(text);
      return { text, gap: natural ? 60 : !whole ? 90 : asks ? 380 : text.length < 16 ? 160 : 260, rate: natural ? 1 : text.length < 16 ? 0.93 : 0.97, pitch: natural ? 1 : asks ? 1.05 : 1 };
    });
  }
  // How much of a reply that is still being written can be said now. The first words go out as soon as they make sense, and more follows only
  // when the voice is about to run out (`dry`): every cut is a break in the voice.
  function ready(rest, { first, dry, done }) {
    if (done) return rest.length;
    const fence = rest.indexOf("```"), open = fence >= 0 && (rest.match(/```/g).length % 2);
    const text = open ? rest.slice(0, rest.lastIndexOf("```")) : rest;
    const end = [...text.matchAll(/(?<!\b(?:e\.g|i\.e|vs)|(?:^|\n)\s*\d+)[.!?:]["')*\]]*\s|\n\n/g)].map((m) => m.index + m[0].length).pop() || 0;
    if (!first) return dry || end > 600 ? end : 0;
    if (end >= 8) return end;
    const clause = text.length > 70 ? [...text.matchAll(/[,;—]\s/g)].map((m) => m.index + m[0].length).filter((i) => i > 25).pop() : 0;
    return clause || 0;
  }

  // ---------- turns ----------
  const OPEN = /(,|\.\.\.|…|\b(and|or|but|so|because|then|if|when|while|where|which|the|an?|to|of|for|with|from|by|is|are|was|um+|uh+m?|hmm+|er+m?|like|well|wait|hold on|let me (think|see)|i|we|my|i'll|we'll|i'm|as|than|into|let's|maybe|actually|basically|its|their|using|trying|going|would|could|should|can|will))[\s.…,!-]*$/i;
  const WHOLE = /\b((think|hope|guess|believe|say) so|(yes|no|yeah|nope),? (it|that|they|this|i|we) (is|are|was|do|does|can|could|will|would|should))[\s.!]*$/i;
  const BRIEF = /^(yes|no|yeah|yep|yup|nope|sure|okay|ok|right|correct|exactly|true|false|done|ready|got it|thanks|thank you)\b.{0,14}[.!]?$|\b(i'm (done|ready|finished)|that's (it|all|my answer|everything)|go ahead|does (that|this) make sense|over to you)[\s.!?]*$/i;
  // How long a silence ends your turn, once the words are known: short after a question or a plain yes, longer after a statement, and long after
  // "and" or "um", because a pause to think is not the end.
  function patience(text) {
    const t = text.trim();
    if (/\?["')]*$/.test(t)) return 900;
    if (OPEN.test(t) && !WHOLE.test(t)) return 5000;
    if (BRIEF.test(t)) return 900;
    return /[.!]["')]*$/.test(t) && t.split(/\s+/).length > 3 || WHOLE.test(t) ? 1500 : 2500;
  }

  // ---------- its own voice in the microphone ----------
  const tokens = (t) => t.toLowerCase().replace(/[’']/g, "").match(/[\p{L}\p{N}]+/gu) || [];
  // What is left of the words heard once those the voice itself was saying are taken out. "" when nothing certain is left.
  function unecho(heard, said) {
    const words = heard.trim().split(/\s+/).filter((w) => tokens(w).length), own = " " + tokens(said).join(" ") + " ", keep = [];
    let cut = false;
    for (let i = 0; i < words.length;) {
      let n = 0;
      while (i + n < words.length && own.includes(" " + tokens(words.slice(i, i + n + 1).join(" ")).join(" ") + " ")) n++;
      if (n >= 3 || (n === words.length && n > 0)) { i += n; cut = true; } else keep.push(words[i++]);
    }
    return cut && keep.length < 3 && !/^(wait|stop|no|sorry|hold on|yes)\b/i.test(keep.join(" ")) ? "" : keep.join(" ");
  }

  // What the voice said since a moment, from lines of { text, until } (until 0: still being said). tail: of a line that ended soon after that
  // moment only the last words, about four a second. An answer in the interviewer's own words is then not taken for its voice.
  const saidSince = (lines, from, tail) => lines.filter((x) => !x.until || x.until > from)
    .map((x) => (tail && x.until ? x.text.trim().split(/\s+/).slice(-Math.ceil((x.until - from) / 250) - 1).join(" ") : x.text)).join(" ");

  // ---------- how it feels ----------
  // Only from the words being said, the last of them that count (a polite "sorry" does not): so the picture never tells more than the voice does, also in a graded interview.
  const FEELS = /(?<sad>\b(?:sorry (?:to hear|for your|you're|you are|you had|that you)|unfortunately|i'm afraid|(?:that's|that is|sounds|must be) (?:really |very |so )?(?:tough|hard|frustrating|sad)|bad luck)\b)|(?<!\b(?:not|never|no|isn't|wasn't|aren't) (?:a |an |so |very |that |really )?)(?<happy>\b(?:hi|hello|welcome|congratulations|congrats|well done|great (?:job|work|start|idea|question|to)|good (?:job|work|start|luck|idea|question)|nice (?:to|work|job|one|idea)|nicely done|happy to|glad|lovely|awesome|fantastic|wonderful|excellent|love (?:that|it)|thank you|thanks)\b|\b(?:great|perfect|nice)(?=[.!,]))/gi;
  const mood = (said) => { const last = [...said.replace(/’/g, "'").matchAll(FEELS)].at(-1); return !last ? "calm" : last.groups.sad ? "sad" : "happy"; };

  // ---------- the browser's voices ----------
  // From Readium's list of tested voices (github.com/readium/speech). Joke and toy voices, children's voices and the old robotic ones never come first.
  const NOVELTY = /^(albert|bad news|bahh|bells|boing|bubbles|cellos|deranged|eddy|flo|fred|good news|grandma|grandpa|hysterical|jester|junior|kathy|organ|pipe organ|ralph|reed|rocko|sandy|shelley|superstar|trinoids|whisper|wobble|zarvox)\b|\b(ana|maisie) online\b/i;
  const natural = (v) => /natural|premium/i.test(`${v.name} ${v.voiceURI || ""}`) || (/^google/i.test(v.name) && !v.localService);
  function rank(v) {
    const id = `${v.name} ${v.voiceURI || ""}`;
    if (/espeak|compact.*\b(aaron|arthur|martha|gordon|catherine|nicky)\b/i.test(id)) return 7;
    if (/multilingual.*natural/i.test(id)) return 0;
    if (/natural|premium|en-\w\w-x-\w+-(network|local)/i.test(id)) return 1;
    if (/enhanced|^alex\b/i.test(id)) return 2;
    if (/^google/i.test(v.name)) return 3;
    if (/^samantha\b/i.test(v.name)) return 4;
    if (/^(daniel|karen|moira|rishi)\b/i.test(v.name)) return 5;
    return 6;
  }
  const english = (all, lang = "en-US") => all.filter((v) => /^en\b/i.test(v.lang) && !NOVELTY.test(v.name)).map((v) => [rank(v), v.lang.replace("_", "-").toLowerCase() === lang.toLowerCase() ? 0 : /^en[-_]us/i.test(v.lang) ? 1 : 2, v])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2].name.localeCompare(b[2].name)).map((x) => x[2]);

  return { aloud, sentences, phrases, ready, patience, unecho, saidSince, mood, english, natural, rank };
})();
if (typeof window !== "undefined") window.voiceText = voiceText;
