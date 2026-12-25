# Introduction round: design

**Why.** People arrive at a mock interview nervous, and today the problem and the clock hit them at once. A short, friendly talk first settles them, as a good interviewer does. It makes them comfortable; it never evaluates them. That is the difference from the Warmup of Build with AI, which stays as it is.

## What the candidate meets

1. They start a graded interview. The page is empty except for the animated interviewer across the middle, one line of large text, and a way to answer. No problem, no editor, no chat panel, and no problem title in the header or the tab.
2. The first line is always the same and needs no model: "Hi, welcome. Before we start, tell me a little about yourself."
3. They type, or press **Talk** for a voice call. The interviewer speaks aloud only after Talk is pressed.
4. It reacts to what they said and asks about a recent project they enjoyed, then one light follow-up. One question at a time, never a technical test.
5. After the third answer it wraps up and the answer field gives way to **I'm ready, show me the problem**.
6. The workspace opens as it does today, and the clock starts then. In Build with AI the graded Warmup opens, unchanged.

**Skip introduction** is there from the first second and does the same as step 6.

## Rules

- **Name:** "Introduction". Build with AI already has a graded "Warmup".
- **Where:** graded interviews only, once, before the first problem. Not in practice, not before the later problems of one interview, not before the build round or the review.
- **Not graded:** its words are stored apart from the interview's chat, so no grader is ever sent them. The screen says so.
- **The interviewer may refer to it** ("you mentioned payments"). The limited assistant of a timed low-level design does not get it.
- **Clock:** it is not running during the introduction. The interview's duration and the notes about losing focus start after it too.
- **Reload:** the introduction comes back at the same point. After it, a reload never brings it back.
- **No model answer:** the error is shown and "I'm ready" appears, so a broken model never locks anyone in.
- **Build with AI:** after an introduction the Warmup does not ask "who are you" again. When it was skipped, the Warmup opens as today.
- **Look:** layout C of the pictures (the interviewer across the full width). It uses the look picked for voice; people who never picked one get Dots here.
- **Reduced motion:** the picture stands still, as in a voice call.

## Not in this version

- A switch in the settings to turn it off (Skip does that).
- The introduction in History.
- Writing the problem while the introduction runs.

## Approaches

| Way | Trade-off |
|---|---|
| **A second mode of the chat that exists (chosen)** | Typing, streaming, both kinds of voice call and the animated stage already work there. Its words need a place of their own |
| A separate screen with its own endpoint | Clean apart, but the voice calls would have to be built a second time |
| A round of its own, like Warmup, Build and Review | Fits Build with AI, but every other interview would get an extra attempt in History, progress and grading |
