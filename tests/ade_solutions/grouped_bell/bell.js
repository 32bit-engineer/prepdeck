import { sentence } from "./words.js";

export function lines(events, me) {
  const groups = new Map();
  for (const e of [...events].sort((a, b) => b.at - a.at)) {
    if (e.userName === me) continue;
    const key = JSON.stringify([e.kind, e.photoTitle]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(e);
  }
  return [...groups.values()].map((group) => {
    const names = [...new Set(group.map((e) => e.userName))];
    return { text: sentence(group[0].kind, names, group[0].photoTitle), at: group[0].at, unread: group.some((e) => !e.wasSeen) };
  });
}

export function badge(events, me) {
  return lines(events, me).filter((line) => line.unread).length;
}
