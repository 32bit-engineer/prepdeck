// What a LeetCode-style JavaScript environment has ready: the ListNode / TreeNode classes. Run before the candidate's code.
class ListNode {
    constructor(val, next) { this.val = val === undefined ? 0 : val; this.next = next === undefined ? null : next; }
}
class TreeNode {
    constructor(val, left, right) { this.val = val === undefined ? 0 : val; this.left = left === undefined ? null : left; this.right = right === undefined ? null : right; }
}
