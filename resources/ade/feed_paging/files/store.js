// Items: { id: number, at: number (ms), actor: string, text: string, private?: boolean }
export class ActivityStore {
  constructor(items = []) {
    this.items = [...items];
  }

  add(item) {
    this.items.push(item);
  }

  remove(id) {
    this.items = this.items.filter((item) => item.id !== id);
  }

  // Newest first. Several items can have the same time: the higher id was written later.
  newestFirst() {
    return [...this.items].sort((a, b) => b.at - a.at || b.id - a.id);
  }
}
