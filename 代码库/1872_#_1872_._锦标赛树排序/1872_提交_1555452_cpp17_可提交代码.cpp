#include <iostream>
#include <utility>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    int n;
    if (!(std::cin >> n)) return 0;
    std::vector<int> values(n + 1);
    for (int i = 1; i <= n; ++i) std::cin >> values[i];

    int leaves = 1;
    while (leaves < n) leaves *= 2;
    std::vector<int> winners(2 * leaves), losers(leaves);
    for (int i = 1; i <= n; ++i) winners[leaves + i - 1] = i;

    auto play = [&](int match) {
        int first = winners[2 * match], second = winners[2 * match + 1];
        if (!first || (second && (values[second] < values[first] ||
                                 (values[second] == values[first] && second < first)))) {
            std::swap(first, second);
        }
        winners[match] = first;
        losers[match] = second;
    };
    for (int match = leaves - 1; match >= 1; --match) play(match);
    for (const auto *tree : {&winners, &losers}) {
        for (int match = 1; match < leaves; ++match) {
            if (match > 1) std::cout.put(' ');
            std::cout << (*tree)[match];
        }
        std::cout.put('\n');
    }

    for (int placed = 0; placed < n; ++placed) {
        int champion = winners[1];
        if (placed) std::cout.put(' ');
        std::cout << values[champion];
        int replaced = leaves + champion - 1;
        winners[replaced] = 0;
        for (int match = replaced / 2; match; match /= 2) play(match);
    }
    std::cout.put('\n');
}
