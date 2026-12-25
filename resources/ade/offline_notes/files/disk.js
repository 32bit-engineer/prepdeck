// What stays on the phone when the app is closed. Like localStorage it only keeps strings.
export class Disk {
  constructor() {
    this.items = new Map();
  }

  get(key) {
    return this.items.has(key) ? this.items.get(key) : null;
  }

  set(key, value) {
    if (typeof value !== "string") throw new TypeError("The disk only keeps strings");
    this.items.set(key, value);
  }
}
