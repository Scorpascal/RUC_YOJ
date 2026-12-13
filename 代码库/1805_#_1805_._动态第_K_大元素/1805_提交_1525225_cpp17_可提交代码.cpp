#include <functional>
#include <iostream>
#include <queue>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, k;
    if (!(std::cin >> n >> k)) return 0;
    std::priority_queue<long long, std::vector<long long>, std::greater<long long>> largest;
    for (int i = 0; i < n; ++i) {
        long long value;
        std::cin >> value;
        if (static_cast<int>(largest.size()) < k) {
            largest.push(value);
        } else if (!largest.empty() && value > largest.top()) {
            largest.pop();
            largest.push(value);
        }
        if (i) std::cout.put(' ');
        std::cout << (!largest.empty() && i + 1 >= k ? largest.top() : -1);
    }
    std::cout.put('\n');
}
