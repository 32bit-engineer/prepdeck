// Press Run to check your work. These checks are a start, not the whole story: add your own.
import { badge, lines } from "./bell.js";
import { SAMPLE } from "./events.js";
import { nameList } from "./words.js";

const results = [];
const check = (name, fn) => {
  try {
    fn();
    results.push(true);
    console.log(`PASS  ${name}`);
  } catch (e) {
    results.push(false);
    console.log(`FAIL  ${name}: ${e.message}`);
  }
};
const equal = (got, want) => {
  if (got !== want) throw new Error(`got ${got}, expected ${want}`);
};
check("names are put into words", () => equal(nameList(["Ann", "Bo", "Cy"]), "Ann, Bo and 1 other"));
check("two likes of one photo are one line", () => equal(lines(SAMPLE, "Me").length, 2));
check("the bell counts what it shows", () => equal(badge(SAMPLE, "Me"), 2));
console.log(`${results.filter(Boolean).length}/${results.length} tests passed`);
