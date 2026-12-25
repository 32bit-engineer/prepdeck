export class Notebook {
  constructor(server, disk) {
    this.server = server;
    this.disk = disk;
    this.localNotes = JSON.parse(disk.get("notes") || "{}"); // id -> { text, version }
  }

  read(id) {
    return this.localNotes[id]?.text ?? "";
  }

  // The save button. Phones get switched off at any moment.
  async write(id, text) {
    const version = await this.server.saveNote(id, text, this.localNotes[id]?.version ?? 0);
    this.localNotes[id] = { text, version };
    this.keepOnDisk();
  }

  keepOnDisk() {
    this.disk.set("notes", JSON.stringify(this.localNotes));
  }

  // Called when the phone finds a connection, and once a minute. Now and then that is at the same moment, or while somebody is typing.
  async sync() {
    // TODO
  }

  // How many notes are not on the server yet. Shown next to the cloud symbol.
  get waiting() {
    return 0; // TODO
  }
}
