#include <iostream>
#include <string>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    std::string line;
    std::getline(std::cin, line);
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (line.empty()) {
        std::cout << "ERROR space\n";
        return 0;
    }
    if (line.size() > 100) {
        std::cout << "ERROR 101\n";
        return 0;
    }
    for (char ch : line) {
        if (ch < 'a' || ch > 'z') {
            std::cout << "ERROR ";
            if (ch != ' ') std::cout.put(ch);
            std::cout.put('\n');
            return 0;
        }
    }

    for (std::size_t begin = 0; begin < line.size();) {
        std::size_t end = begin + 1;
        while (end < line.size() && line[end] == line[begin]) ++end;
        std::cout << line[begin] << end - begin;
        begin = end;
    }
    std::cout.put('\n');
}
