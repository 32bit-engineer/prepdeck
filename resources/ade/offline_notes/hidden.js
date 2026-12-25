import { Disk } from "./disk.js";
import { Notebook } from "./notebook.js";
import { Server } from "./server.js";

const check = async (name, fn) => {
  try {
    await Promise.race([fn(), new Promise((_, late) => setTimeout(late, 1500))]);
    console.log(`\n@@ PASS ${name}`);
  } catch {
    console.log(`\n@@ FAIL ${name}`);
  }
};
const assert = (ok) => { if (!ok) throw new Error("no"); };
const fresh = () => { const server = new Server(), disk = new Disk(); return { server, disk, book: new Notebook(server, disk) }; };
const away = async (texts) => { const all = fresh(); all.server.online = false; for (const [id, text] of texts) await all.book.write(id, text).catch(() => {}); return all; };

await check("kept", async () => { const { book, server } = fresh(); server.online = false; await book.write("a", "one"); await book.write("b", "two"); assert(book.read("a") === "one" && book.read("b") === "two" && book.waiting === 2 && server.saves === 0); });
await check("sent_later", async () => { const { book, server } = await away([["a", "one"], ["b", "two"]]); server.online = true; await book.sync(); assert(server.notes.get("a").text === "one" && server.notes.get("b").text === "two" && book.waiting === 0); });
await check("last_text", async () => { const { book, server } = await away([["a", "1"], ["a", "2"], ["a", "3"]]); assert(book.waiting === 1); server.online = true; await book.sync(); assert(server.notes.get("a").text === "3" && server.saves === 1 && server.notes.size === 1); });
await check("app_closed", async () => { const { server, disk } = await away([["a", "one"]]); const again = new Notebook(server, disk); assert(again.read("a") === "one" && again.waiting === 1); server.online = true; await again.sync(); assert(server.notes.get("a").text === "one"); });
await check("not_sent_again", async () => { const { book, server, disk } = await away([["a", "one"]]); server.online = true; await book.sync(); await book.sync(); const again = new Notebook(server, disk); assert(again.waiting === 0); await again.sync(); assert(server.saves === 1); await again.write("a", "more"); assert(server.notes.get("a").text === "more" && server.notes.size === 1); });
await check("still_away", async () => { const { book, server } = await away([["a", "one"]]); await book.sync(); assert(book.waiting === 1 && book.read("a") === "one"); server.online = true; await book.sync(); assert(book.waiting === 0 && server.saves === 1); });
await check("two_at_once", async () => { const { book, server } = await away([["a", "one"], ["b", "two"]]); server.online = true; await Promise.all([book.sync(), book.sync()]); assert(server.saves === 2 && server.notes.size === 2 && book.waiting === 0); });
await check("typing_meanwhile", async () => { const { book, server } = await away([["a", "one"]]); server.online = true; const sending = book.sync(); await new Promise((r) => setTimeout(r, 1)); const typed = book.write("a", "two"); await sending; await typed; await book.sync(); assert(book.read("a") === "two" && server.notes.get("a").text === "two" && server.notes.size === 1 && book.waiting === 0); });
await check("both_texts", async () => {
  const { book, server } = fresh();
  await book.write("a", "start");
  server.online = false;
  await book.write("a", "mine").catch(() => {});
  server.online = true;
  server.notes.set("a", { text: "theirs", version: 2 });
  await book.sync();
  await book.sync();
  assert(server.notes.get("a").text === "theirs" && server.notes.get("a-copy").text === "mine" && book.read("a") === "theirs" && book.read("a-copy") === "mine" && book.waiting === 0);
});
await check("others_still_go", async () => {
  const { book, server } = await away([["a", "mine"], ["b", "two"]]);
  server.online = true;
  server.notes.set("a", { text: "theirs", version: 4 });
  await book.sync();
  assert(server.notes.get("b")?.text === "two" && server.notes.get("a").text === "theirs");
});
process.exit(0); // code that never stops does not hold up the result
