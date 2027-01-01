// Threads that wait between two jobs, as the engine's do: starting them would be most of a small one.
#pragma once

#include <atomic>
#include <condition_variable>
#include <functional>
#include <mutex>
#include <thread>
#include <vector>

struct crew {
    std::mutex m;
    std::condition_variable begin, end;
    std::function<void()> job;
    size_t round = 0, left = 0;
    bool over = false;
    std::vector<std::thread> threads;

    explicit crew(int n) {
        for (int i = 0; i < n; ++i) {
            threads.emplace_back([this] {
                std::unique_lock<std::mutex> lock(m);
                for (size_t seen = 0;;) {
                    begin.wait(lock, [&] { return over || round != seen; });
                    if (over) { return; }
                    seen = round;
                    lock.unlock(); job(); lock.lock();
                    if (--left == 0) { end.notify_one(); }
                }
            });
        }
    }
    ~crew() {
        { std::lock_guard<std::mutex> lock(m); over = true; }
        begin.notify_all();
        for (auto & t : threads) { t.join(); }
    }
    // work(i) for every i below n
    void run(size_t n, const std::function<void(size_t)> & work) {
        std::atomic<size_t> next{0};
        std::unique_lock<std::mutex> lock(m);
        job = [&] { for (size_t i; (i = next++) < n; ) { work(i); } };
        left = threads.size(); round++;
        begin.notify_all();
        end.wait(lock, [this] { return left == 0; });
    }
};
