// An event: { id, kind, userName, photoTitle, at, wasSeen }
// kind: "like", "comment" or "follow". userName: the name of the person who did it. photoTitle: a title, null for a follow.
// at: seconds. wasSeen: whether they saw it already. The list is shared with other pages, in no particular order.
export const SAMPLE = [
  { id: 1, kind: "like", userName: "Ann", photoTitle: "Sunset", at: 100, wasSeen: false },
  { id: 2, kind: "like", userName: "Bo", photoTitle: "Sunset", at: 200, wasSeen: false },
  { id: 3, kind: "comment", userName: "Bo", photoTitle: "Sunset", at: 300, wasSeen: false },
];
