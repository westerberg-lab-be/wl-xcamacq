// Lines and steps in C++ (include/xspectator/lines.hpp): `Lines::step`'s discipline, and the threshold at the exact
// floor. Every value, state and message is also held to the Python reference by tests/test_lines.py.

#include "xspectator/lines.hpp"

#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iterator>
#include <limits>
#include <span>
#include <vector>

#include "allocations.hpp"

using namespace xspectator;
using message::Keypoint;

namespace {

const std::string kFixtures = XSPECTATOR_TESTS "/fixtures/signals";

message::Table fixture_table() {
  std::ifstream in(kFixtures + "/table.bin", std::ios::binary);
  std::vector<char> chars((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  std::vector<std::byte> bytes(chars.size());
  std::memcpy(bytes.data(), chars.data(), chars.size());
  const auto table = message::unpack_table(bytes);
  if (!table) throw std::runtime_error("tests/fixtures/signals/table.bin is not a table message");
  return *table;
}

}  // namespace

TEST(Lines, AllocatesNothing) {
  const auto table = fixture_table();
  const SignalSet set = load_signals(kFixtures + "/example.toml", table);
  Lines lines(set);
  std::vector<Keypoint> keypoints(set.keypoints, Keypoint{10.0f, 10.0f, 0.9f});
  std::vector<float> features(set.features, -20.0f);
  std::array<std::uint8_t, message::kSlots> status{};
  std::vector<Line> out(set.rules.size());
  CountAllocations counted;
  for (std::size_t n = 0; n < 2000; ++n) {
    keypoints[n % keypoints.size()].likelihood = n % 3 ? 1.0f : std::numeric_limits<float>::quiet_NaN();
    status[n % message::kSlots] = static_cast<std::uint8_t>(n % 7);
    features[n % features.size()] = n % 11 ? -20.0f : std::numeric_limits<float>::quiet_NaN();
    lines.step(keypoints, std::span<const std::uint8_t, message::kSlots>(status), features, out);
  }
  EXPECT_EQ(counted.count(), 0U);
}

TEST(Lines, ALikelihoodAtTheFloorIsNotUnderItsThreshold) {
  // 0.7 has no exact float: the likelihood 0.7f is below the floor, so it must be drawn under its threshold.
  const auto table = fixture_table();
  SignalSet set = load_signals(kFixtures + "/example.toml", table);
  set.rules[0].floor = 0.7;
  Lines lines(set);
  std::vector<Keypoint> keypoints(set.keypoints, Keypoint{10.0f, 10.0f, 0.7f});
  const std::vector<float> features(set.features, -20.0f);
  const std::array<std::uint8_t, message::kSlots> status{};
  std::vector<Line> out(set.rules.size());
  lines.step(keypoints, std::span<const std::uint8_t, message::kSlots>(status), features, out);
  EXPECT_LT(out[0].value, out[0].threshold);
  keypoints[set.rules[0].keypoints[0]].likelihood = std::nextafter(0.7f, 1.0f);
  lines.step(keypoints, std::span<const std::uint8_t, message::kSlots>(status), features, out);
  EXPECT_GE(out[0].value, out[0].threshold);
}

TEST(Steps, RefusesRowsOfAnotherLengthAndAStepOfNoLength) {
  SignalSet set;
  set.rules.resize(2);
  EXPECT_THROW(Steps(set, 0, {}), std::invalid_argument);
  Steps steps(set, 50'000'000, {});
  message::RecordView record;
  const std::vector<Line> lines(2, Line{1.0f, 0.5f});
  EXPECT_THROW(steps.add(record, lines), std::invalid_argument);
}
