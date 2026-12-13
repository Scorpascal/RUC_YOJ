#include <iostream>
#include <iterator>
#include <set>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n)) return 0;
    std::set<int> values;
    for (int i = 0; i < n; ++i) {
        int operation, value;
        std::cin >> operation >> value;
        if (operation == 1) {
            values.insert(value);
        } else if (operation == 2) {
            values.erase(value);
        } else if (operation == 3) {
            auto next = values.upper_bound(value);
            std::cout << (next == values.end() ? -1 : *next) << '\n';
        } else {
            auto next = values.lower_bound(value);
            std::cout << (next == values.begin() ? -1 : *std::prev(next)) << '\n';
        }
    }
}
