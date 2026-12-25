// Press Run to check your work. These checks are a start, not the whole story: add your own.
import { Board } from "./board.js";
import { moveCard } from "./moves.js";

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
const fresh = () => {
  const board = new Board([{ id: "todo", title: "To do" }, { id: "doing", title: "Doing", maxCards: 2 }, { id: "done", title: "Done", isDone: true }]);
  for (const id of ["a", "b", "c"]) board.addCard("todo", { id, title: `Task ${id}` }, 1);
  return board;
};
const ids = (board, column) => board.column(column).cards.map((c) => c.id).join("");

check("new cards go to the bottom", () => equal(ids(fresh(), "todo"), "abc"));
check("a card moves to another column", () => {
  const board = fresh();
  moveCard(board, "b", "doing", 0, 2);
  equal(ids(board, "todo"), "ac");
  equal(ids(board, "doing"), "b");
});
check("a card moves up in its column", () => {
  const board = fresh();
  moveCard(board, "c", "todo", 0, 2);
  equal(ids(board, "todo"), "cab");
});
console.log(`${results.filter(Boolean).length}/${results.length} tests passed`);
