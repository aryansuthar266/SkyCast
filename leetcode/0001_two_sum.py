# Solves LeetCode 1 (Two Sum) using a dictionary for O(n) lookup.


def two_sum(nums: list[int], target: int) -> list[int]:
    """Return indices of the two numbers in nums that add up to target."""
    seen: dict[int, int] = {}
    for index, value in enumerate(nums):
        needed = target - value
        if needed in seen:
            return [seen[needed], index]
        seen[value] = index
    return []


if __name__ == "__main__":
    assert two_sum([2, 7, 11, 15], 9) == [0, 1]
    assert two_sum([3, 2, 4], 6) == [1, 2]
    print("0001 Two Sum passed!")
