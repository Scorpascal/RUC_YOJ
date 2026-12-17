#include <algorithm>
#include <array>
#include <iostream>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n)) return 0;
    std::vector<int> values(n), next(n);
    for (int &value : values) std::cin >> value;
    int maximum = *std::max_element(values.begin(), values.end());
    for (long long place = 1; place == 1 || place <= maximum; place *= 10) {
        std::array<int, 10> count{}, position{};
        auto digit = [place](int value) { return (value / place) % 10; };
        for (int value : values) ++count[digit(value)];
        for (int i = 1; i < 10; ++i) position[i] = position[i - 1] + count[i - 1];
        for (int value : values) next[position[digit(value)]++] = value;
        values.swap(next);
        for (int i = 0; i < n; ++i) {
            if (i) std::cout.put(' ');
            std::cout << values[i];
        }
        std::cout.put('\n');
    }
}
