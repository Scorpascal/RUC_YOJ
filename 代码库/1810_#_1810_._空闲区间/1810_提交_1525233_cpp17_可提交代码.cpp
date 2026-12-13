#include <algorithm>
#include <iostream>
#include <iterator>
#include <map>

class Line {
    static constexpr int lastPosition = 1000000;
    std::map<int, int> occupied;

public:
    void occupy(int left, int right) {
        auto it = occupied.lower_bound(left);
        if (it != occupied.begin() && std::prev(it)->second >= left - 1) --it;
        while (it != occupied.end() && it->first <= right + 1) {
            left = std::min(left, it->first);
            right = std::max(right, it->second);
            it = occupied.erase(it);
        }
        occupied.emplace_hint(it, left, right);
    }

    void release(int left, int right) {
        auto it = occupied.lower_bound(left);
        if (it != occupied.begin() && std::prev(it)->second >= left) --it;
        while (it != occupied.end() && it->first <= right) {
            auto [start, end] = *it;
            it = occupied.erase(it);
            if (start < left) occupied.emplace_hint(it, start, left - 1);
            if (end > right) {
                occupied.emplace_hint(it, right + 1, end);
                break;
            }
        }
    }

    int freeLength(int position) const {
        auto next = occupied.upper_bound(position);
        int left = 1;
        if (next != occupied.begin()) {
            int end = std::prev(next)->second;
            if (end >= position) return 0;
            left = end + 1;
        }
        int right = next == occupied.end() ? lastPosition : next->first - 1;
        return right - left + 1;
    }
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n)) return 0;
    Line line;
    for (int i = 0; i < n; ++i) {
        int operation, left;
        std::cin >> operation >> left;
        if (operation == 3) {
            std::cout << line.freeLength(left) << '\n';
        } else {
            int right;
            std::cin >> right;
            if (operation == 1) line.occupy(left, right);
            else line.release(left, right);
        }
    }
}
