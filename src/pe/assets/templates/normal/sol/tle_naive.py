# 遅い解の例（ここでは 1 要素ずつ無駄に足し直す O(N^2)）
n = int(input())
a = list(map(int, input().split()))
total = 0
for i in range(n):
    total = sum(a[: i + 1])
print(total)
