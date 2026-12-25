#pragma once

// A counting `operator new`, linked into every test program: a test arms it around the code that must not allocate
// and reads how many times that code asked for heap memory. Every later task's "allocates nothing" test uses it.

#include <cstddef>
#include <span>

/// How many times heap memory was asked for, by any form of `operator new` on any thread, while armed. A direct call
/// to `malloc` is not seen.
std::size_t allocations() noexcept;

/// Where the counted requests came from: the address each `operator new` returns to, in the order counted, the first
/// `kCallersKept` of them. A test names the library an address is in with `dladdr`.
inline constexpr std::size_t kCallersKept = 1 << 18;
std::span<void* const> allocation_callers() noexcept;

/// Counting starts from 0 when armed and stops when disarmed; what was counted is kept until the next `arm`.
void arm_allocations() noexcept;
void disarm_allocations() noexcept;

/// As `arm_allocations`, but only what the calling thread asks for is counted until the next `arm_allocations*`: a
/// library's own worker threads are left out. `xspectator-measure` counts the thread that runs pose so.
void arm_allocations_on_this_thread() noexcept;

/// What this thread asks for is not counted from now on: one that writes files may ask.
void leave_this_thread_out() noexcept;

/// Arms on construction, disarms on destruction.
class CountAllocations {
 public:
  CountAllocations() noexcept { arm_allocations(); }
  /// Only what this thread asks for: a library's idle workers from an earlier test of the same process may ask too.
  explicit CountAllocations(bool this_thread_only) noexcept { this_thread_only ? arm_allocations_on_this_thread() : arm_allocations(); }
  ~CountAllocations() { disarm_allocations(); }
  CountAllocations(const CountAllocations&) = delete;
  CountAllocations& operator=(const CountAllocations&) = delete;
  std::size_t count() const noexcept { return allocations(); }
};
