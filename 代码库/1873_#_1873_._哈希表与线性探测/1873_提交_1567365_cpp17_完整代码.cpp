constexpr int probeMode = 0;
#include <iostream>
#include <string>
#include <utility>
#include <vector>

class Table {
    enum State { unused, occupied, deleted };
    struct Slot { int key = 0, value = 0; State state = unused; };
    struct Location { int match = -1, free = -1; };

    std::vector<Slot> slots;
    std::vector<int> offsets;
    int capacity, live = 0, tombstones = 0;

    static int nextPrime(int n) {
        if (n <= 2) return 2;
        if (n % 2 == 0) ++n;
        for (;; n += 2) {
            bool prime = true;
            for (int factor = 3; factor * factor <= n; factor += 2) {
                if (n % factor == 0) {
                    prime = false;
                    break;
                }
            }
            if (prime) return n;
        }
    }

    void reset(int size) {
        capacity = size;
        slots.assign(size, Slot{});
        offsets.clear();
        offsets.reserve(size + 1);
        offsets.push_back(0);
        if constexpr (probeMode == 0) {
            for (int i = 1; i < size; ++i) offsets.push_back(i);
        } else {
            // For an odd prime, the remaining squares repeat these residues.
            // Modulo 2, the nonzero residue is reached at i = 1.
            for (int i = 1; i <= size / 2; ++i) {
                int square = static_cast<int>(1LL * i * i % size);
                offsets.push_back(square);
                if constexpr (probeMode == 2) offsets.push_back(size - square);
            }
        }
        tombstones = 0;
    }

    Location locate(int key) const {
        int start = key % capacity;
        Location result;
        for (int offset : offsets) {
            int index = start + offset;
            if (index >= capacity) index -= capacity;
            const Slot &slot = slots[index];
            if (slot.state == occupied) {
                if (slot.key == key) return {index, result.free};
            } else {
                if (result.free == -1) result.free = index;
                if (slot.state == unused) break;
            }
        }
        return result;
    }

    void rebuild() {
        auto old = std::move(slots);
        reset(nextPrime(4 * live));
        for (const Slot &slot : old) {
            if (slot.state == occupied) slots[locate(slot.key).free] = slot;
        }
    }

public:
    explicit Table(int size) { reset(size); }

    void hit(int key) const {
        int index = locate(key).match;
        if (index < 0) std::cout << "-1\n";
        else std::cout << index << ' ' << slots[index].value << '\n';
    }
    bool put(int key, int value) {
        Location where = locate(key);
        if (where.match >= 0) return false;
        Slot &slot = slots[where.free];
        if (slot.state == deleted) --tombstones;
        slot = {key, value, occupied};
        ++live;
        if (2 * (live + tombstones) > capacity) rebuild();
        return true;
    }
    bool remove(int key) {
        int index = locate(key).match;
        if (index < 0) return false;
        slots[index].state = deleted;
        --live;
        ++tombstones;
        if (3 * live < tombstones) rebuild();
        return true;
    }
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int capacity, queries;
    if (!(std::cin >> capacity >> queries)) return 0;
    Table table(capacity);
    std::string command;
    for (int i = 0; i < queries; ++i) {
        int key;
        std::cin >> command >> key;
        if (command == "hit") table.hit(key);
        else if (command == "put") {
            int value;
            std::cin >> value;
            std::cout << table.put(key, value) << '\n';
        } else {
            std::cout << table.remove(key) << '\n';
        }
    }
}
