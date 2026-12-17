#include <algorithm>
#include <iostream>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n)) return 0;
    std::vector<int> values(n);
    for (int &value : values) std::cin >> value;
    auto extremes = std::minmax_element(values.begin(), values.end());
    int low = *extremes.first, high = *extremes.second;
    if (low == high) {
        std::cout << "0\n";
        return 0;
    }

    // At least one adjacent gap is at least ceil((high-low)/(n-1)).
    int width = (high - low + n - 2) / (n - 1);
    struct Bucket { int minimum = -1, maximum = -1; };
    std::vector<Bucket> buckets((high - low) / width + 1);
    for (int value : values) {
        auto &bucket = buckets[(value - low) / width];
        if (bucket.minimum == -1) bucket.minimum = value;
        else bucket.minimum = std::min(bucket.minimum, value);
        bucket.maximum = std::max(bucket.maximum, value);
    }
    int answer = 0, previous = low;
    for (const auto &bucket : buckets) {
        if (bucket.minimum == -1) continue;
        answer = std::max(answer, bucket.minimum - previous);
        previous = bucket.maximum;
    }
    std::cout << answer << '\n';
}
