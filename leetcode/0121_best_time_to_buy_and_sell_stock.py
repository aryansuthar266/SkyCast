# Solves LeetCode 121 (Best Time to Buy and Sell Stock) in a single pass.


def max_profit(prices: list[int]) -> int:
    """Return the maximum profit achievable from one buy and one later sell."""
    min_price = float("inf")
    best_profit = 0
    for price in prices:
        if price < min_price:
            min_price = price
        elif price - min_price > best_profit:
            best_profit = int(price - min_price)
    return best_profit


if __name__ == "__main__":
    assert max_profit([7, 1, 5, 3, 6, 4]) == 5
    assert max_profit([7, 6, 4, 3, 1]) == 0
    print("0121 Best Time to Buy and Sell Stock passed!")
