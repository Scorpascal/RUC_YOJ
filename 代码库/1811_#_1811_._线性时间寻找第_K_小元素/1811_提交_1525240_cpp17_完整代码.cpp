#include <chrono>
#include <random>
#include <utility>
#include <vector>

void quickselect(std::vector<long long> &values, int rank) {
    std::mt19937 random(static_cast<unsigned>(
        std::chrono::steady_clock::now().time_since_epoch().count()));
    int left = 0, right = static_cast<int>(values.size());
    while (right - left > 1) {
        std::uniform_int_distribution<int> choose(left, right - 1);
        long long pivot = values[choose(random)];
        int less = left, i = left, greater = right;
        while (i < greater) {
            if (values[i] < pivot) std::swap(values[less++], values[i++]);
            else if (values[i] > pivot) std::swap(values[i], values[--greater]);
            else ++i;
        }
        if (rank < less) right = less;
        else if (rank >= greater) left = greater;
        else return;
    }
}
#include <iostream>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, k;
    if (!(std::cin >> n >> k)) return 0;
    std::vector<long long> values(n);
    for (auto &value : values) std::cin >> value;
    quickselect(values, k - 1);
    std::cout << values[k - 1] << '\n';
}
