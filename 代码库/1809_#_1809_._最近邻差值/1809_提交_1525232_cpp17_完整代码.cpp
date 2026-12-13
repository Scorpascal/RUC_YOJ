#include <algorithm>
#include <iostream>
#include <iterator>
#include <limits>
#include <set>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n)) return 0;
    std::set<long long> values;
    long long total = 0;
    for (int i = 0; i < n; ++i) {
        long long value;
        std::cin >> value;
        auto next = values.lower_bound(value);
        if (next != values.end() && *next == value) continue;
        if (!values.empty()) {
            long long nearest = std::numeric_limits<long long>::max();
            if (next != values.end()) nearest = *next - value;
            if (next != values.begin()) nearest = std::min(nearest, value - *std::prev(next));
            total += nearest;
        }
        values.insert(next, value);
    }
    std::cout << total << '\n';
}
