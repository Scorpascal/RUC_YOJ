#include <iostream>
#include <iterator>
#include <map>

class HashTable {
    const long long capacity;
    std::map<long long, long long> slotsByKey;
    std::map<long long, long long> occupiedRuns;

    long long firstFreeAtOrAfter(long long start) const {
        auto next = occupiedRuns.upper_bound(start);
        if (next != occupiedRuns.begin()) {
            auto previous = std::prev(next);
            if (previous->second >= start) return previous->second + 1;
        }
        return start;
    }

    void occupy(long long position) {
        auto next = occupiedRuns.lower_bound(position);
        if (next != occupiedRuns.begin()) {
            auto previous = std::prev(next);
            if (previous->second == position - 1) {
                previous->second = position;
                if (next != occupiedRuns.end() && next->first == position + 1) {
                    previous->second = next->second;
                    occupiedRuns.erase(next);
                }
                return;
            }
        }
        long long end = position;
        if (next != occupiedRuns.end() && next->first == position + 1) {
            end = next->second;
            next = occupiedRuns.erase(next);
        }
        occupiedRuns.emplace_hint(next, position, end);
    }

public:
    explicit HashTable(long long capacity) : capacity(capacity) {}

    void insert(long long key) {
        if (slotsByKey.find(key) != slotsByKey.end()) return;
        long long home = key % capacity;
        if (home < 0) home += capacity;
        // A new key takes the first non-occupied slot, including a tombstone.
        long long position = firstFreeAtOrAfter(home);
        if (position == capacity) position = firstFreeAtOrAfter(0);
        if (position == capacity) return;
        occupy(position);
        slotsByKey.emplace(key, position);
    }

    void erase(long long key) {
        auto found = slotsByKey.find(key);
        if (found == slotsByKey.end()) return;
        long long position = found->second;
        slotsByKey.erase(found);

        auto run = std::prev(occupiedRuns.upper_bound(position));
        auto [start, end] = *run;
        auto next = std::next(run);
        if (start < position) run->second = position - 1;
        else occupiedRuns.erase(run);
        if (position < end) occupiedRuns.emplace_hint(next, position + 1, end);
    }

    long long find(long long key) const {
        // Deletion creates a tombstone, so an existing key stays reachable.
        auto found = slotsByKey.find(key);
        return found == slotsByKey.end() ? -1 : found->second;
    }
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    long long capacity;
    int q;
    if (!(std::cin >> capacity >> q)) return 0;
    HashTable table(capacity);
    for (int i = 0; i < q; ++i) {
        char operation;
        long long key;
        std::cin >> operation >> key;
        if (operation == 'I') table.insert(key);
        else if (operation == 'D') table.erase(key);
        else std::cout << table.find(key) << '\n';
    }
}
