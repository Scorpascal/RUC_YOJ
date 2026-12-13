#include <iostream>

using Int128 = __int128_t;
using UInt128 = __uint128_t;

void writeUnsigned(UInt128 value) {
    char digits[40];
    char *end = digits + sizeof(digits), *start = end;
    do {
        *--start = static_cast<char>('0' + value % 10);
        value /= 10;
    } while (value);
    std::cout.write(start, end - start);
}

void writeSigned(Int128 value) {
    if (value < 0) {
        std::cout.put('-');
        writeUnsigned(UInt128(0) - static_cast<UInt128>(value));
    } else {
        writeUnsigned(static_cast<UInt128>(value));
    }
}
#include <functional>
#include <queue>
#include <utility>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n)) return 0;
    std::vector<UInt128> files;
    files.reserve(n);
    for (int i = 0; i < n; ++i) {
        unsigned long long size;
        std::cin >> size;
        files.push_back(size);
    }
    std::priority_queue<UInt128, std::vector<UInt128>, std::greater<UInt128>> smallest(
        std::greater<UInt128>{}, std::move(files));
    UInt128 total = 0;
    std::vector<UInt128> merged;
    if (n > 1) merged.reserve(n - 1);
    while (smallest.size() > 1) {
        UInt128 first = smallest.top();
        smallest.pop();
        UInt128 size = first + smallest.top();
        smallest.pop();
        total += size;
        merged.push_back(size);
        smallest.push(size);
    }
    writeUnsigned(total);
    std::cout.put('\n');
    for (std::size_t i = 0; i < merged.size(); ++i) {
        if (i) std::cout.put(' ');
        writeUnsigned(merged[i]);
    }
    std::cout.put('\n');
}
