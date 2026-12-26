// Where the card's samples lie on the program's clock (include/xspectator/sample_clock.hpp).

#include <gtest/gtest.h>

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <random>

#include "allocations.hpp"
#include "xspectator/sample_clock.hpp"

using namespace xspectator;

namespace {

constexpr std::int64_t kStart = 1'700'000'000'123'456'789, kMs = 1'000'000;

daq::DaqFacts card(double rate_hz = 2000) {
  daq::DaqFacts f;
  f.rate_hz = rate_hz;
  return f;
}

/// The frames from `first` on, their last one taken at its count's time, arriving `late_ns` later.
daq::Block block(std::uint64_t first, std::uint32_t frames, std::int64_t late_ns = 0, double rate_hz = 2000) {
  return {0, first, kStart + daq::sample_ns(first + frames - 1, rate_hz) + late_ns, frames, {}};
}

std::int64_t truth(std::uint64_t frame, double rate_hz = 2000) { return kStart + daq::sample_ns(frame, rate_hz); }

/// Blocks of 10 ms from `from` to before `end`, all late by the same. The last placed time less the true one.
std::int64_t feed(SampleClock& clock, std::uint64_t from, std::uint64_t end, std::int64_t late_ns = 0) {
  std::int64_t off = 0;
  for (std::uint64_t at = from; at < end; at += 20) off = clock.place(block(at, 20, late_ns)) - truth(at + 19);
  return off;
}

}  // namespace

TEST(SampleClock, BlocksOfAnySizeThatComeEvenlyAreWhereTheyCame) {
  SampleClock clock(card());
  std::uint64_t at = 7;  // the count need not start at 0
  for (const std::uint32_t frames : {1U, 7U, 20U, 5000U, 1U, 500U}) {
    EXPECT_EQ(clock.place(block(at, frames)), truth(at + frames - 1));
    at += frames;
  }
  EXPECT_EQ(clock.time_of(static_cast<double>(at - 1) - 100.5), truth(at - 1) - 50'250'000);
}

TEST(SampleClock, TheCardsStatedDelayIsTakenOff) {
  daq::DaqFacts f = card();
  f.delay_ms = 3;
  SampleClock clock(f);
  EXPECT_EQ(clock.place(block(0, 20, 3 * kMs)), truth(19));
}

TEST(SampleClock, ALateBlockMovesNothing) {
  SampleClock clock(card());
  EXPECT_EQ(feed(clock, 0, 4000), 0);
  for (int i = 0; i < 5; ++i) {  // held up by 50 ms, and those behind it with it
    const auto at = static_cast<std::uint64_t>(4000 + 20 * i);
    const std::int64_t off = clock.place(block(at, 20, (50 - 10 * i) * kMs)) - truth(at + 19);
    EXPECT_GE(off, 0);
    EXPECT_LE(off, 5000);  // 100 ppm of 50 ms
  }
  EXPECT_TRUE(clock.settled(4000));
  EXPECT_EQ(feed(clock, 4100, 4200), 0);
}

TEST(SampleClock, AFirstBlockThatIsLateIsMendedByTheNextAndTheTimesAreNotBelievedForASecond) {
  SampleClock clock(card());
  EXPECT_FALSE(clock.settled(0));
  EXPECT_EQ(clock.place(block(0, 20, 50 * kMs)), truth(19) + 50 * kMs);
  EXPECT_EQ(clock.place(block(20, 20)), truth(39));
  EXPECT_EQ(clock.time_of(5), truth(5));  // the first block's frames too, by what is known now
  EXPECT_EQ(feed(clock, 40, 2100), 0);
  EXPECT_FALSE(clock.settled(2019));
  EXPECT_TRUE(clock.settled(2020));
}

TEST(SampleClock, FramesThatNeverCameChangeNothing) {
  SampleClock clock(card());
  feed(clock, 0, 4000);
  const std::int64_t off = clock.place(block(24'000, 20, 30 * kMs)) - truth(24'019);
  EXPECT_LE(off, 1'001'000);  // 100 ppm of the 10 s between
  EXPECT_TRUE(clock.settled(24'000));
}

TEST(SampleClock, ACardThatWasGoneOrCountsAgainStartsAfresh) {
  for (const int how : {0, 1, 2}) {
    SampleClock clock(card());
    feed(clock, 0, 4000);
    if (how == 0) clock.restart();
    daq::Block b = block(how == 0 ? 4000 : how == 1 ? 0 : 3999, 20, 0);
    b.arrived_ns = kStart + 90'000 * kMs;
    EXPECT_EQ(clock.place(b), b.arrived_ns) << how;
    EXPECT_FALSE(clock.settled(b.first_sample + 1999)) << how;
    EXPECT_TRUE(clock.settled(b.first_sample + 2000)) << how;
  }
}

TEST(SampleClock, ClocksThatRunApartAreFollowed) {
  for (const double rate_hz : {2000.0, 50'000.0}) {
    for (const std::uint32_t frames : {1U, static_cast<std::uint32_t>(rate_hz / 100)}) {
      for (const int ppm : {-100, 100}) {
        SampleClock clock(card(rate_hz));
        std::mt19937 rng(3);
        std::uniform_int_distribution<std::int64_t> late(0, 5 * kMs);
        std::int64_t worst = 0;
        const double seconds = frames == 1 ? 60 : 600;
        for (std::uint64_t at = 0; at < static_cast<std::uint64_t>(seconds * rate_hz); at += frames) {
          const std::int64_t apart = daq::sample_ns(at + frames - 1, rate_hz) / 1'000'000 * ppm;
          const std::int64_t off = clock.place(block(at, frames, apart + late(rng), rate_hz)) - truth(at + frames - 1, rate_hz) - apart;
          if (clock.settled(at)) worst = std::max(worst, std::abs(off));
        }
        EXPECT_LT(worst, kMs) << rate_hz << " " << frames << " " << ppm;
      }
    }
  }
}

TEST(SampleClock, ACountThatNoLongerFitsTheProgramsClockIsNotBelievedAndThenMended) {
  SampleClock later(card());  // 20 ms later for good: samples that the card lost and did not count, or a clock that was set
  feed(later, 0, 4000);
  EXPECT_LE(feed(later, 4000, 5980, 20 * kMs), 100'000);
  EXPECT_TRUE(later.settled(5980));
  EXPECT_EQ(feed(later, 5980, 6020, 20 * kMs), 20 * kMs);
  EXPECT_FALSE(later.settled(6019));
  EXPECT_EQ(feed(later, 6020, 9000, 20 * kMs), 20 * kMs);
  EXPECT_TRUE(later.settled(9000));

  SampleClock earlier(card());  // every block so far was late
  feed(earlier, 0, 4000, 20 * kMs);
  EXPECT_TRUE(earlier.settled(3999));
  EXPECT_EQ(feed(earlier, 4000, 4020), 0);
  EXPECT_FALSE(earlier.settled(4019));

  SampleClock long_blocks(card());  // one late block of more than a second is no sign of it
  long_blocks.place(block(0, 5000));
  EXPECT_LE(long_blocks.place(block(5000, 5000, 50 * kMs)) - truth(9999), 251'000);
  EXPECT_TRUE(long_blocks.settled(9999));
}

TEST(SampleClock, LateBlocksWithOneAmongThemThatIsNotAreNoSignOfIt) {
  SampleClock clock(card());
  feed(clock, 0, 4000);
  for (std::uint64_t at = 4000; at < 10'000; at += 20) {
    const bool near = at / 20 % 10 == 9;
    EXPECT_LE(clock.place(block(at, 20, (near ? 2 : 20) * kMs)) - truth(at + 19), 400'000);
  }
  EXPECT_TRUE(clock.settled(9999));
}

TEST(SampleClock, AllocatesNothing) {
  CountAllocations counted;
  SampleClock clock(card());
  feed(clock, 0, 4000);
  clock.restart();
  feed(clock, 0, 4000, 20 * kMs);
  EXPECT_TRUE(clock.time_of(3) != 0 && clock.settled(3999));
  EXPECT_EQ(counted.count(), 0U);
}
