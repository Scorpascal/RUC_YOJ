#include <algorithm>
#include <iostream>
#include <set>
#include <vector>

struct Team {
    int id;
    int score;
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    int n;
    if (!(std::cin >> n)) return 0;
    std::set<long long> core;
    for (int i = 0; i < n; ++i) {
        long long resource;
        std::cin >> resource;
        core.insert(resource);
    }

    int m, k;
    std::cin >> m >> k;
    std::vector<Team> teams(m);
    for (auto &team : teams) {
        int collected;
        std::cin >> team.id >> collected;
        team.score = 0;
        for (int i = 0; i < collected; ++i) {
            long long resource;
            std::cin >> resource;
            if (core.count(resource)) ++team.score;
        }
    }
    std::sort(teams.begin(), teams.end(), [](const Team &a, const Team &b) {
        if (a.score != b.score) return a.score > b.score;
        return a.id < b.id;
    });

    const int cutoff = teams[k - 1].score;
    for (int i = 0; i < m && teams[i].score >= cutoff; ++i) {
        if (i) std::cout.put(' ');
        std::cout << teams[i].id;
    }
    std::cout.put('\n');
}
