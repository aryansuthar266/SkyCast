# Solves LeetCode 242 (Valid Anagram) by comparing character frequency counts.

from collections import Counter


def is_anagram(s: str, t: str) -> bool:
    """Return True if t is an anagram of s, else False."""
    return Counter(s) == Counter(t)


if __name__ == "__main__":
    assert is_anagram("anagram", "nagaram") is True
    assert is_anagram("rat", "car") is False
    print("0242 Valid Anagram passed!")
