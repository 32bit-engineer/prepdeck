import { Conflict, Offline } from "./server.js";

export class Notebook {
  constructor(server, disk) {
    this.server = server;
    this.disk = disk;
    this.localNotes = JSON.parse(disk.get("notes") || "{}");
    this.running = null;
  }

  read(id) {
    return this.localNotes[id]?.text ?? "";
  }

  async write(id, text) {
    this.localNotes[id] = { text, version: this.localNotes[id]?.version ?? 0, unsent: true };
    this.keepOnDisk();
    await this.sync();
  }

  sync() {
    return (this.running ??= this.sendAll().finally(() => { this.running = null; }));
  }

  get waiting() {
    return Object.values(this.localNotes).filter((note) => note.unsent).length;
  }

  keepOnDisk() {
    this.disk.set("notes", JSON.stringify(this.localNotes));
  }

  async sendAll() {
    const next = () => Object.keys(this.localNotes).find((key) => this.localNotes[key].unsent);
    for (let id = next(); id; id = next()) {
      const { text, version } = this.localNotes[id];
      try {
        const saved = await this.server.saveNote(id, text, version);
        this.localNotes[id] = { text: this.localNotes[id].text, version: saved, unsent: this.localNotes[id].text !== text };
      } catch (e) {
        if (e instanceof Offline) return;
        if (!(e instanceof Conflict)) throw e;
        this.localNotes[`${id}-copy`] = { text: this.localNotes[id].text, version: 0, unsent: true };
        this.localNotes[id] = { ...e.theirs, unsent: false };
      }
      this.keepOnDisk();
    }
  }
}
