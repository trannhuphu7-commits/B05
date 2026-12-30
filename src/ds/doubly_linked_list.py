"""Custom Doubly Linked List with sentinel HEAD and TAIL nodes.

Supports O(1) insert_front, remove_node, move_to_front, and pop_back.
Aligned with Week 5 lecture (Linked Lists / Doubly Linked Lists).
"""

from __future__ import annotations

from typing import Any


class DLLNode:
    __slots__ = ("key", "value", "size_bytes", "freq", "bucket", "prev", "next")

    def __init__(
        self,
        key: Any,
        value: Any,
        size_bytes: int = 0,
        freq: int = 1,
        bucket: Any = None,
    ) -> None:
        self.key = key
        self.value = value
        self.size_bytes = size_bytes
        self.freq = freq
        self.bucket = bucket
        self.prev: DLLNode | None = None
        self.next: DLLNode | None = None


class DoublyLinkedList:
    """Doubly linked list bounded by sentinel HEAD and TAIL dummy nodes."""

    def __init__(self) -> None:
        self.head = DLLNode("__HEAD__", None)
        self.tail = DLLNode("__TAIL__", None)
        self.head.next = self.tail
        self.tail.prev = self.head
        self._size: int = 0

    def insert_front(self, node: DLLNode) -> None:
        """Insert an unlinked node immediately after HEAD in O(1)."""
        first = self.head.next
        node.prev = self.head
        node.next = first
        self.head.next = node
        if first is not None:
            first.prev = node
        self._size += 1

    def remove_node(self, node: DLLNode) -> DLLNode:
        """Unlink a node currently inside this list in O(1)."""
        if node is self.head or node is self.tail:
            raise ValueError("Cannot remove sentinel node.")
        if node.prev is None or node.next is None:
            raise ValueError("Node is not linked in a list.")
        node.prev.next = node.next
        node.next.prev = node.prev
        node.prev = None
        node.next = None
        self._size -= 1
        return node

    def move_to_front(self, node: DLLNode) -> None:
        """Move an existing node to the MRU position (after HEAD) in O(1)."""
        if node is self.head.next:
            return
        self.remove_node(node)
        self.insert_front(node)

    def pop_back(self) -> DLLNode | None:
        """Remove and return the node immediately before TAIL in O(1)."""
        if self._size == 0:
            return None
        last = self.tail.prev
        if last is None or last is self.head:
            return None
        return self.remove_node(last)

    def peek_back(self) -> DLLNode | None:
        """Return the node immediately before TAIL without removing it."""
        if self._size == 0:
            return None
        last = self.tail.prev
        if last is None or last is self.head:
            return None
        return last

    def is_empty(self) -> bool:
        return self._size == 0

    def __len__(self) -> int:
        return self._size

    def clear(self) -> None:
        self.head.next = self.tail
        self.tail.prev = self.head
        self._size = 0

    def to_list(self) -> list[DLLNode]:
        """Return nodes from HEAD.next (newest/MRU) to TAIL.prev (oldest/LRU)."""
        result: list[DLLNode] = []
        current = self.head.next
        while current is not None and current is not self.tail:
            result.append(current)
            current = current.next
        return result
