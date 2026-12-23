#include "allocations.hpp"

#include <algorithm>
#include <atomic>
#include <cstdlib>
#include <new>

// Every form is replaced, though the language would send most of them to the first: the address sanitizer brings its
// own for each one left out, uncounted, and then objects when ours frees it. As wl-xeyes' tests/cpp/allocations.cpp
// does, with a flag that arms it.

namespace {

std::atomic<bool> armed{false};
std::atomic<std::size_t> count{0};
thread_local bool uncounted = false;
thread_local char this_thread = 0;            // its address names the thread
std::atomic<const char*> only{nullptr};      // the one thread counted, or every thread when null

void* callers[kCallersKept];                  // who asked, for allocation_callers()

void note(void* caller) noexcept {
  if (!armed.load(std::memory_order_relaxed) || uncounted) return;
  const char* one = only.load(std::memory_order_relaxed);
  if (one != nullptr && one != &this_thread) return;
  const std::size_t i = count.fetch_add(1, std::memory_order_relaxed);
  if (i < kCallersKept) callers[i] = caller;
}

void* counted(void* caller, std::size_t size) noexcept {
  note(caller);
  return std::malloc(size ? size : 1);
}

void* counted(void* caller, std::size_t size, std::align_val_t align) noexcept {
  note(caller);
  const auto a = static_cast<std::size_t>(align);
  return std::aligned_alloc(a, size ? (size + a - 1) / a * a : a);
}

void* or_throw(void* p) {
  if (!p) throw std::bad_alloc();
  return p;
}

}  // namespace

std::size_t allocations() noexcept { return count.load(); }
std::span<void* const> allocation_callers() noexcept { return {callers, std::min(count.load(), kCallersKept)}; }
void arm_allocations() noexcept {
  only.store(nullptr);
  count.store(0);
  armed.store(true);
}
void arm_allocations_on_this_thread() noexcept {
  only.store(&this_thread);
  count.store(0);
  armed.store(true);
}
void disarm_allocations() noexcept { armed.store(false); }
void leave_this_thread_out() noexcept { uncounted = true; }

using std::align_val_t;
using std::nothrow_t;
using std::size_t;

void* operator new(size_t n) { return or_throw(counted(__builtin_return_address(0), n)); }
void* operator new[](size_t n) { return or_throw(counted(__builtin_return_address(0), n)); }
void* operator new(size_t n, const nothrow_t&) noexcept { return counted(__builtin_return_address(0), n); }
void* operator new[](size_t n, const nothrow_t&) noexcept { return counted(__builtin_return_address(0), n); }
void* operator new(size_t n, align_val_t a) { return or_throw(counted(__builtin_return_address(0), n, a)); }
void* operator new[](size_t n, align_val_t a) { return or_throw(counted(__builtin_return_address(0), n, a)); }
void* operator new(size_t n, align_val_t a, const nothrow_t&) noexcept { return counted(__builtin_return_address(0), n, a); }
void* operator new[](size_t n, align_val_t a, const nothrow_t&) noexcept { return counted(__builtin_return_address(0), n, a); }

void operator delete(void* p) noexcept { std::free(p); }
void operator delete[](void* p) noexcept { std::free(p); }
void operator delete(void* p, size_t) noexcept { std::free(p); }
void operator delete[](void* p, size_t) noexcept { std::free(p); }
void operator delete(void* p, const nothrow_t&) noexcept { std::free(p); }
void operator delete[](void* p, const nothrow_t&) noexcept { std::free(p); }
void operator delete(void* p, align_val_t) noexcept { std::free(p); }
void operator delete[](void* p, align_val_t) noexcept { std::free(p); }
void operator delete(void* p, size_t, align_val_t) noexcept { std::free(p); }
void operator delete[](void* p, size_t, align_val_t) noexcept { std::free(p); }
void operator delete(void* p, align_val_t, const nothrow_t&) noexcept { std::free(p); }
void operator delete[](void* p, align_val_t, const nothrow_t&) noexcept { std::free(p); }
