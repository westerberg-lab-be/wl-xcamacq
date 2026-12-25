// States in C++ (include/xspectator/states.hpp): what they keep over a long session, on the fixture's own numbers, and
// the hash of the settings. Every state and factor is also held to the Python reference by tests/test_states.py.

#include "xspectator/states.hpp"

#include <gtest/gtest.h>

#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

#include "allocations.hpp"
#include "xspectator/sha256.hpp"

using namespace xspectator;

namespace {

const std::string kFixtures = XSPECTATOR_TESTS "/fixtures";

message::Table fixture_table() {
  std::ifstream in(kFixtures + "/signals/table.bin", std::ios::binary);
  std::vector<char> chars((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  std::vector<std::byte> bytes(chars.size());
  std::memcpy(bytes.data(), chars.data(), chars.size());
  const auto table = message::unpack_table(bytes);
  if (!table) throw std::runtime_error("tests/fixtures/signals/table.bin is not a table message");
  return *table;
}

/// Every camera due in every set, no calibration and no head shape: only for the tests that are of none of them.
const SignalsRig kEachSet{{1, 1, 1, 1, 1}, nullptr, nullptr};

StateSet fixture_set() {
  const message::Table table = fixture_table();
  return load_states(kFixtures + "/states/example.toml", table, load_signals(kFixtures + "/signals/example.toml", table));
}

/// A record of an animal whose shaking is `db`, its keypoints still but for a sway.
struct Animal {
  explicit Animal(const StateSet& set) : sound(set.features) {
    for (std::size_t slot = 0; slot < message::kSlots; ++slot) keypoints[slot].resize(set.keypoints[slot]);
    for (std::size_t slot = 0; slot < message::kSlots; ++slot) view.keypoints[slot] = keypoints[slot];
    view.sound = sound;
  }
  const message::RecordView& at(std::uint64_t set, float db) {
    view.set = set;
    for (auto& all : keypoints)
      for (std::size_t i = 0; i < all.size(); ++i)
        all[i] = {static_cast<float>(10 * i) + std::sin(static_cast<float>(set)), static_cast<float>(5 * i), 1.0f};
    std::fill(sound.begin(), sound.end(), db);
    return view;
  }
  std::array<std::vector<message::Keypoint>, message::kSlots> keypoints;
  std::vector<float> sound;
  message::RecordView view;
};

}  // namespace

TEST(States, KeepWhatTheySetAsideOverEightHours) {
  const StateSet set = fixture_set();
  constexpr double kRate = 10;  // the holds are in seconds, so a slow camera makes the same minutes
  States states(set, {}, kRate, kEachSet);
  Animal animal(set);
  std::size_t asked = 0;
  {
    CountAllocations counted(true);
    for (std::uint64_t n = 0; n < 8 * 3600 * 10; ++n) {
      states.step(animal.at(n, n % 36000 < 1200 && n > 36000 ? 20.0f : 0.0f));
      if (n == 5998) { EXPECT_EQ(states.now()[1].why, page::kWhyLearning); }
      if (n == 6000) { EXPECT_EQ(states.now()[1].state, 0); }  // the fixture's first ten minutes are over
      if (n == 37000) { EXPECT_EQ(states.now()[1].sources.size(), 1U); }
    }
    asked = counted.count();
  }
  EXPECT_EQ(asked, 0U);
  const Usual usual = states.close("2026-12-24");
  ASSERT_EQ(usual.sessions.size(), 1U);
  EXPECT_EQ(usual.sessions[0].sources.back().minutes.size(), 480U);
}

TEST(States, NameWhatIsOutWithNothingAsked) {
  const StateSet set = fixture_set();
  States states(set, {}, 10, kEachSet);
  Animal animal(set);
  animal.view.status = {1, 1, 1, 0, 0};  // both side face cameras and a body camera lost, from the start
  CountAllocations counted(true);
  for (std::uint64_t n = 0; n < 6100; ++n) states.step(animal.at(n, 0));
  EXPECT_EQ(counted.count(), 0U);
  const auto now = states.now();
  EXPECT_EQ(now[0].out.size(), 2U);
  ASSERT_EQ(now[1].out.size(), 1U);
  EXPECT_EQ(now[1].out[0].source, set.movement[0].name);
  EXPECT_EQ(now[1].out[0].why, 1);
  EXPECT_TRUE(now[1].usual_today);
  EXPECT_FALSE(now[1].usual_past);
}

TEST(States, TodayStartsWhenItsSourceDoesWithNothingAsked) {
  const StateSet set = fixture_set();
  constexpr std::int64_t kLabNs = 1'766'102'400'000'000'000, kSetNs = 100'000'000;
  States states(set, {}, 10, kEachSet);
  Animal animal(set);
  CountAllocations counted(true);
  for (std::uint64_t n = 0; n < 7 * 600 + 6000 + 10; ++n) {
    animal.view.status[set.movement[0].slot] = n < 7 * 600 ? 1 : 0;  // out for the first seven minutes
    message::RecordView record = animal.at(n, 0);
    record.mid_lab_ns = kLabNs + static_cast<std::int64_t>(n) * kSetNs;
    states.step(record);
    if (n == 6000) { EXPECT_EQ(states.now()[1].today_from_us, kLabNs / 1000); }
  }
  EXPECT_EQ(counted.count(), 0U);
  EXPECT_TRUE(states.now()[1].out.empty());
  EXPECT_EQ(states.now()[1].today_from_us, kLabNs / 1000 + 7 * 60'000'000LL);
}

TEST(States, MinutesStopAtADaysWorth) {
  StateSet set = fixture_set();
  set.restless_hold_s = 1;
  States states(set, {}, 10, kEachSet);
  Animal animal(set);
  for (std::uint64_t n = 0; n < 20000; ++n) states.step(animal.at(n, 0));
  EXPECT_EQ(states.close("2026-12-24").sessions[0].sources[0].minutes.size(), kMaxMinutes);
}

TEST(States, AFarSetPassesItsEmptyMinutesAtOnce) {
  const StateSet set = fixture_set();
  States states(set, {}, 100, kEachSet);
  Animal animal(set);
  for (std::uint64_t n = 0; n < 6000; ++n) states.step(animal.at(n, 0));
  states.step(animal.at(1ULL << 62, 0));  // a loop over each minute would not end
  EXPECT_EQ(states.close("2026-12-24").sessions[0].sources[0].minutes.size(), 1U);
}

TEST(States, RefuseARateAndADayThatAreNone) {
  const StateSet set = fixture_set();
  EXPECT_THROW(States(set, {}, 0, kEachSet), std::invalid_argument);
  const States states(set, {}, 100, kEachSet);
  for (const char* day : {"", "today", "2026-12-2x", "2026/12/24", "2026-12-24 "})
    EXPECT_THROW(states.close(day), UsualError);
  EXPECT_TRUE(states.close("2026-12-24").sessions.empty());  // nothing measured: no session
}

TEST(States, SaveNeverReplacesABrokenUsual) {
  const auto path = std::filesystem::path(::testing::TempDir()) / "xspectator_broken_usual.json";
  std::ofstream(path) << "{\"v\":1,";
  EXPECT_THROW(save_usual(path.string(), {}, "animal"), UsualError);
  std::ifstream in(path);
  EXPECT_EQ(std::string((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>()), "{\"v\":1,");
  std::filesystem::remove(path);
  for (const std::string& animal : {std::string(), std::string("a\tb"), std::string(65, 'x'), std::string("\xff")}) {
    EXPECT_THROW(save_usual(path.string(), {}, animal), UsualError);
    EXPECT_FALSE(std::filesystem::exists(path));
  }
}

TEST(States, SayABlockedCameraAsItself) {
  const StateSet set = fixture_set();
  for (const auto& [status, why] : {std::pair<std::uint8_t, std::uint8_t>{6, 10}, {1, 1}}) {
    States states(set, {}, 10, kEachSet);
    Animal animal(set);
    animal.view.status = {status, status, status, 0, 0};
    for (std::uint64_t n = 0; n < 6100; ++n) states.step(animal.at(n, 0));
    const auto now = states.now();
    EXPECT_EQ(now[0].state, 2);
    EXPECT_EQ(now[0].why, why);
    ASSERT_EQ(now[0].out.size(), 2U);
    EXPECT_EQ(now[0].out[0].why, why);
    ASSERT_EQ(now[1].out.size(), 1U);
    EXPECT_EQ(now[1].out[0].source, set.movement[0].name);
    EXPECT_EQ(now[1].out[0].why, why);
  }
}

TEST(States, ACameraNeverDueIsNoData) {  // and no median is taken of nothing
  const StateSet set = fixture_set();
  States states(set, {}, 10, kEachSet);
  Animal animal(set);
  animal.view.status = {5, 5, 5, 0, 0};
  CountAllocations counted(true);
  for (std::uint64_t n = 0; n < 6100; ++n) states.step(animal.at(n, 0));
  EXPECT_EQ(counted.count(), 0U);
  const auto now = states.now();
  EXPECT_EQ(now[0].state, 2);
  EXPECT_EQ(now[0].why, page::kWhyNoData);
  ASSERT_EQ(now[1].out.size(), 1U);
  EXPECT_EQ(now[1].out[0].why, page::kWhyNoData);
}

TEST(Sha256, IsTheStandards) {  // FIPS 180-4's examples; tests/test_states.py holds it to hashlib as well
  EXPECT_EQ(sha256_hex(""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
  EXPECT_EQ(sha256_hex("abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  EXPECT_EQ(sha256_hex("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"),
            "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
}
