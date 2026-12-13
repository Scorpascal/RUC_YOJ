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
#include <algorithm>
#include <tuple>
#include <utility>
#include <vector>

struct Point {
    long long x, y, weight;
    int id;
};

bool comesBefore(const Point &a, const Point &b) {
    return std::tie(a.x, a.y, a.id) < std::tie(b.x, b.y, b.id);
}

UInt128 squareDifference(long long a, long long b) {
    Int128 difference = static_cast<Int128>(a) - b;
    UInt128 magnitude = static_cast<UInt128>(difference < 0 ? -difference : difference);
    return magnitude * magnitude;
}

struct DistanceSquared {
    UInt128 low;
    bool carry;

    static DistanceSquared between(long long x, long long y, long long xx, long long yy) {
        UInt128 a = squareDifference(x, xx), b = squareDifference(y, yy);
        return {a + b, a + b < a};
    }
    friend bool operator<(DistanceSquared a, DistanceSquared b) {
        return a.carry != b.carry ? a.carry < b.carry : a.low < b.low;
    }
    friend bool operator==(DistanceSquared a, DistanceSquared b) {
        return a.carry == b.carry && a.low == b.low;
    }
    void write() const {
        if (!carry) {
            writeUnsigned(low);
            return;
        }
        // Divide the 129-bit value by ten; its quotient fits in 128 bits.
        constexpr UInt128 highQuotient = ~UInt128(0) / 10;
        constexpr unsigned highRemainder = static_cast<unsigned>(~UInt128(0) % 10) + 1;
        const unsigned remainder = static_cast<unsigned>(low % 10) + highRemainder;
        writeUnsigned(low / 10 + highQuotient + remainder / 10);
        std::cout.put(static_cast<char>('0' + remainder % 10));
    }
};

struct Rectangle {
    long long left, bottom, right, top;

    bool contains(const Point &point) const {
        return left <= point.x && point.x <= right && bottom <= point.y && point.y <= top;
    }
    bool contains(const Rectangle &other) const {
        return left <= other.left && other.right <= right &&
               bottom <= other.bottom && other.top <= top;
    }
    bool intersects(const Rectangle &other) const {
        return left <= other.right && other.left <= right &&
               bottom <= other.top && other.bottom <= top;
    }
    DistanceSquared distance(long long x, long long y) const {
        return DistanceSquared::between(x, y, std::clamp(x, left, right), std::clamp(y, bottom, top));
    }
};

class KdTree {
    struct Node {
        Rectangle box;
        Int128 weight;
        int start, end;
        int left = -1, right = -1;
        int first;
    };

    std::vector<Point> points;
    std::vector<Node> nodes;
    int root = -1;

    int build(int start, int end) {
        const Point &firstPoint = points[start];
        Node node{{firstPoint.x, firstPoint.y, firstPoint.x, firstPoint.y},
                  0, start, end, -1, -1, start};
        auto &box = node.box;
        for (int i = start + 1; i < end; ++i) {
            box.left = std::min(box.left, points[i].x);
            box.bottom = std::min(box.bottom, points[i].y);
            box.right = std::max(box.right, points[i].x);
            box.top = std::max(box.top, points[i].y);
        }
        if (end - start <= 8 || (box.left == box.right && box.bottom == box.top)) {
            for (int i = start; i < end; ++i) {
                node.weight += points[i].weight;
                if (comesBefore(points[i], points[node.first])) node.first = i;
            }
        } else {
            int middle = start + (end - start) / 2;
            const auto width = static_cast<unsigned long long>(box.right) - box.left;
            const auto height = static_cast<unsigned long long>(box.top) - box.bottom;
            bool splitX = width >= height;
            std::nth_element(points.begin() + start, points.begin() + middle, points.begin() + end,
                             [splitX](const Point &a, const Point &b) {
                if (splitX) return comesBefore(a, b);
                return std::tie(a.y, a.x, a.id) < std::tie(b.y, b.x, b.id);
            });
            node.left = build(start, middle);
            node.right = build(middle, end);
            const auto &a = nodes[node.left], &b = nodes[node.right];
            node.weight = a.weight + b.weight;
            node.first = comesBefore(points[a.first], points[b.first]) ? a.first : b.first;
        }
        nodes.push_back(node);
        return static_cast<int>(nodes.size()) - 1;
    }

    void search(int id, long long x, long long y, DistanceSquared bound,
                int &best, DistanceSquared &distance) const {
        const Node &node = nodes[id];
        if (best >= 0 && !(bound < distance) &&
            (!(bound == distance) || !comesBefore(points[node.first], points[best]))) return;
        if (node.left == -1) {
            // Coincident points have identical distance; visit only their tie winner.
            if (node.box.left == node.box.right && node.box.bottom == node.box.top) {
                best = node.first;
                distance = bound;
                return;
            }
            for (int i = node.start; i < node.end; ++i) {
                auto current = DistanceSquared::between(x, y, points[i].x, points[i].y);
                if (best < 0 || current < distance ||
                    (current == distance && comesBefore(points[i], points[best]))) {
                    best = i;
                    distance = current;
                }
            }
            return;
        }

        int first = node.left, second = node.right;
        auto a = nodes[first].box.distance(x, y), b = nodes[second].box.distance(x, y);
        if (b < a || (a == b && comesBefore(points[nodes[second].first], points[nodes[first].first]))) {
            std::swap(first, second);
            std::swap(a, b);
        }
        search(first, x, y, a, best, distance);
        search(second, x, y, b, best, distance);
    }

    void count(int id, const Rectangle &area, int &number, Int128 &weight) const {
        const Node &node = nodes[id];
        if (!area.intersects(node.box)) return;
        if (area.contains(node.box)) {
            number += node.end - node.start;
            weight += node.weight;
        } else if (node.left != -1) {
            count(node.left, area, number, weight);
            count(node.right, area, number, weight);
        } else {
            for (int i = node.start; i < node.end; ++i) {
                if (area.contains(points[i])) {
                    ++number;
                    weight += points[i].weight;
                }
            }
        }
    }

public:
    explicit KdTree(std::vector<Point> input) : points(std::move(input)) {
        nodes.reserve(points.size() / 4 + 1);
        if (!points.empty()) root = build(0, static_cast<int>(points.size()));
    }

    std::pair<int, DistanceSquared> nearest(long long x, long long y) const {
        int best = -1;
        DistanceSquared distance{0, false};
        search(root, x, y, nodes[root].box.distance(x, y), best, distance);
        return {points[best].id, distance};
    }

    std::pair<int, Int128> inRange(const Rectangle &area) const {
        int number = 0;
        Int128 weight = 0;
        if (root != -1) count(root, area, number, weight);
        return {number, weight};
    }
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, q;
    if (!(std::cin >> n >> q)) return 0;
    std::vector<Point> points(n);
    for (int i = 0; i < n; ++i) {
        std::cin >> points[i].x >> points[i].y >> points[i].weight;
        points[i].id = i + 1;
    }
    KdTree tree(std::move(points));
    for (int i = 0; i < q; ++i) {
        Rectangle area;
        std::cin >> area.left >> area.bottom >> area.right >> area.top;
        auto [number, weight] = tree.inRange(area);
        std::cout << number << ' ';
        writeSigned(weight);
        std::cout.put('\n');
    }
}
