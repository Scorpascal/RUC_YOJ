#include <iostream>
#include <map>
#include <set>
#include <string>

struct Task {
    long long id, priority;
    int arrival;
};

struct EarlierRun {
    bool operator()(const Task &first, const Task &second) const {
        if (first.priority != second.priority) return first.priority > second.priority;
        return first.arrival < second.arrival;
    }
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int q;
    if (!(std::cin >> q)) return 0;
    std::set<Task, EarlierRun> pending;
    std::map<long long, decltype(pending)::iterator> location;
    for (int time = 0; time < q; ++time) {
        std::string command;
        std::cin >> command;
        if (command == "RUN") {
            if (pending.empty()) {
                std::cout << "EMPTY\n";
            } else {
                auto next = pending.begin();
                std::cout << next->id << '\n';
                location.erase(next->id);
                pending.erase(next);
            }
            continue;
        }
        long long id;
        std::cin >> id;
        if (command == "ADD") {
            long long priority;
            std::cin >> priority;
            location.emplace(id, pending.insert({id, priority, time}).first);
        } else {
            auto found = location.find(id);
            if (command == "CHANGE") {
                long long priority;
                std::cin >> priority;
                Task task = *found->second;
                pending.erase(found->second);
                task.priority = priority;
                found->second = pending.insert(task).first;
            } else {
                pending.erase(found->second);
                location.erase(found);
            }
        }
    }
}
