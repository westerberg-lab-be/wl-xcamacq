// Named signals in C++ (include/xspectator/signals.hpp): the signal file read against the fixture table, every setting
// refused by name, and `step`'s discipline. Every rule is also run, set by set, against the Python judge by
// tests/test_signals.py and tests/test_sound.py through tests/cpp/replay.cpp.

#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>
#include <sstream>
#include <string>
#include <vector>

#include "allocations.hpp"
#include "xspectator/message.hpp"
#include "xspectator/signals.hpp"

using namespace xspectator;
using message::Keypoint;
using message::SignalState;

namespace {

namespace fs = std::filesystem;
const fs::path kFixtures = XSPECTATOR_TESTS "/fixtures/signals";

message::Table fixture_table() {
  std::ifstream in(kFixtures / "table.bin", std::ios::binary);
  std::vector<char> chars((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  std::vector<std::byte> bytes(chars.size());
  std::memcpy(bytes.data(), chars.data(), chars.size());
  const auto table = message::unpack_table(bytes);
  if (!table) throw std::runtime_error("tests/fixtures/signals/table.bin is not a table message");
  return *table;
}

std::string fixture_text() {
  std::ifstream in(kFixtures / "example.toml");
  return {std::istreambuf_iterator<char>(in), {}};
}

/// Every camera due in every set, no calibration and no head shape: only for the tests that are of none of them.
const SignalsRig kEachSet{{1, 1, 1, 1, 1}, nullptr, nullptr};

struct Folder {
  Folder() : path(fs::temp_directory_path() / ("xspectator-signals-" + std::to_string(reinterpret_cast<std::uintptr_t>(this)))) {
    fs::create_directories(path);
  }
  ~Folder() { fs::remove_all(path); }
  fs::path path;
};

/// The key a file whose text this is gets refused by, or "nothing".
std::string refused_by(const std::string& text, const message::Table& table) {
  Folder folder;
  std::ofstream(folder.path / "signals.toml") << text;
  try {
    load_signals((folder.path / "signals.toml").string(), table);
  } catch (const SignalsError& e) {
    return e.key();
  }
  return "nothing";
}

/// The text with `key` taken out of the table headed `[section]`, a list that runs on over lines included.
std::string without(const std::string& text, const std::string& section, const std::string& key) {
  std::istringstream lines(text);
  std::string out, current;
  int open = 0;
  bool skipping = false;
  for (std::string line; std::getline(lines, line);) {
    if (skipping) {
      open += static_cast<int>(std::count(line.begin(), line.end(), '[') - std::count(line.begin(), line.end(), ']'));
      if (open <= 0) skipping = false;
      continue;
    }
    if (line.rfind('[', 0) == 0) current = line.substr(1, line.find(']') - 1);
    if (current == section && line.rfind(key + " =", 0) == 0) {
      open = static_cast<int>(std::count(line.begin(), line.end(), '[') - std::count(line.begin(), line.end(), ']'));
      skipping = open > 0;
      continue;
    }
    out += line + "\n";
  }
  return out;
}

/// Every section of the file and the keys written in it, in order.
std::vector<std::pair<std::string, std::vector<std::string>>> sections(const std::string& text) {
  std::vector<std::pair<std::string, std::vector<std::string>>> out;
  std::istringstream lines(text);
  for (std::string line; std::getline(lines, line);) {
    if (line.rfind('[', 0) == 0) {
      out.push_back({line.substr(1, line.find(']') - 1), {}});
    } else if (!out.empty() && !line.empty() && std::isalpha(static_cast<unsigned char>(line[0]))) {
      out.back().second.push_back(line.substr(0, line.find(' ')));
    }
  }
  return out;
}

TEST(SignalFile, TheFixtureLoadsInTheTablesOrder) {
  const auto table = fixture_table();
  const SignalSet set = load_signals((kFixtures / "example.toml").string(), table);
  ASSERT_EQ(set.rules.size(), table.signals.size());
  for (std::size_t r = 0; r < set.rules.size(); ++r) EXPECT_EQ(set.rules[r].name, table.signals[r]);
  const Rule& hand = set.rules[0];
  EXPECT_EQ(hand.name, "hand_up_left");
  EXPECT_EQ(hand.kind, RuleKind::inside);
  EXPECT_EQ(hand.slot, 2);
  const std::size_t body_left = table.cameras[0].keypoints.size() + table.cameras[1].keypoints.size();
  EXPECT_EQ(hand.keypoints, (std::vector<std::size_t>{body_left}));  // hand_l, the body cameras' first keypoint
  EXPECT_EQ(hand.polygon.size(), 4U);
  EXPECT_EQ(hand.on_after_ms, 30.0);
  const auto& screen = *std::find_if(set.rules.begin(), set.rules.end(), [](const Rule& r) { return r.name == "face_to_screen"; });
  EXPECT_TRUE(screen.pair);
  EXPECT_EQ(screen.slot, -1);
  const auto& chewing = *std::find_if(set.rules.begin(), set.rules.end(), [](const Rule& r) { return r.name == "chewing_heard"; });
  EXPECT_EQ(chewing.band, 2);
  EXPECT_EQ(set.sound.band1, (std::array<double, 2>{300.0, 1500.0}));
  EXPECT_FALSE(set.sound.band2.has_value());
  EXPECT_EQ(set.sound.sentinel_hold_ms, 20.0);
  // Every any and all comes after what it reads.
  for (std::size_t i = 0; i < set.order.size(); ++i)
    for (std::size_t of : set.rules[set.order[i]].of)
      EXPECT_LT(std::find(set.order.begin(), set.order.end(), of) - set.order.begin(), static_cast<std::ptrdiff_t>(i));
}

TEST(SignalFile, AMissingSettingIsRefusedByName) {
  const auto table = fixture_table();
  const std::string text = fixture_text();
  ASSERT_EQ(refused_by(text, table), "nothing");
  std::size_t tried = 0;
  for (const auto& [section, keys] : sections(text))
    for (const auto& key : keys) {
      if (key.rfind("band", 0) == 0) continue;  // a band is optional as a pair, below
      EXPECT_EQ(refused_by(without(text, section, key), table), section + "." + key);
      ++tried;
    }
  EXPECT_GT(tried, 100U);
  EXPECT_EQ(refused_by(without(text, "sound", "band1_high_hz"), table), "sound.band1_high_hz");
  EXPECT_EQ(refused_by(without(without(text, "sound", "band1_high_hz"), "sound", "band1_low_hz"), table), "nothing");
}

TEST(SignalFile, AWrongSettingIsRefusedByName) {
  const auto table = fixture_table();
  const std::string text = fixture_text();
  const auto with_in = [](const std::string& base, const std::string& section, const std::string& key,
                          const std::string& value) {
    std::string out = without(base, section, key);
    const std::string head = "[" + section + "]\n";
    return out.insert(out.find(head) + head.size(), key + " = " + value + "\n");
  };
  const auto with = [&](const std::string& section, const std::string& key, const std::string& value) {
    return with_in(text, section, key, value);
  };
  EXPECT_EQ(refused_by(with("signal.hand_up_left", "floor", "1.5"), table), "signal.hand_up_left.floor");
  EXPECT_EQ(refused_by(with("signal.hand_up_left", "floor", "true"), table), "signal.hand_up_left.floor");
  EXPECT_EQ(refused_by(with("signal.hand_up_left", "kind", "\"near\""), table), "signal.hand_up_left.kind");
  EXPECT_EQ(refused_by(with("signal.hand_up_left", "camera", "\"tail_cam\""), table), "signal.hand_up_left.camera");
  EXPECT_EQ(refused_by(with("signal.hand_up_left", "keypoint", "\"tongue\""), table), "signal.hand_up_left.keypoint");
  EXPECT_EQ(refused_by(with("signal.hand_up_left", "polygon", "[[0, 0], [1, 1]]"), table), "signal.hand_up_left.polygon");
  EXPECT_EQ(refused_by(with("signal.hand_up_left", "gain", "2"), table), "signal.hand_up_left.gain");
  EXPECT_EQ(refused_by(with("signal.mouth_open", "keypoints", "[\"mouth_top\"]"), table), "signal.mouth_open.keypoints");
  EXPECT_EQ(refused_by(with("signal.mouth_open", "reference", "[\"eye_l\", \"eye_l\"]"), table), "signal.mouth_open.reference");
  EXPECT_EQ(refused_by(with("signal.present", "share", "0"), table), "signal.present.share");
  EXPECT_EQ(refused_by(with("signal.moving", "window_ms", "0"), table), "signal.moving.window_ms");
  EXPECT_EQ(refused_by(with("signal.voice", "feature", "\"pitch\""), table), "signal.voice.feature");
  EXPECT_EQ(refused_by(with("signal.licking", "of", "[\"licking\"]"), table), "signal.licking.of");
  // A circle is refused at the first of its signals in the table's order.
  EXPECT_EQ(refused_by(with_in(with("signal.licking", "of", "[\"both_hands_up\"]"), "signal.both_hands_up", "of",
                               "[\"licking\"]"), table),
            "signal.licking.of");
  EXPECT_EQ(refused_by(with("sound", "window_ms", "-1"), table), "sound.window_ms");
  EXPECT_EQ(refused_by(with("sound", "band1_high_hz", "200.0"), table), "sound.band1_high_hz");
  EXPECT_EQ(refused_by(text + "\n[signal.tail_up]\nkind = \"seen\"\n", table), "signal.tail_up");
  EXPECT_EQ(refused_by(text + "\n[colors]\nnavy = 1\n", table), "colors");
  std::string no_voice = text;
  no_voice.replace(no_voice.find("[signal.voice]"), std::string("[signal.voice]").size(), "[signal.not_voice]");
  EXPECT_EQ(refused_by(no_voice, table), "signal.voice");
}

// step ---------------------------------------------------------------------------------------------------------------

struct Inputs {
  explicit Inputs(const message::Table& table) {
    for (const auto& c : table.cameras)
      for (std::size_t i = 0; i < c.keypoints.size(); ++i) keypoints.push_back({50.0f, 60.0f, 1.0f});
    features.assign(table.sound.size(), -60.0f);
  }
  std::vector<Keypoint> keypoints;
  std::array<std::uint8_t, message::kSlots> status{};
  std::vector<float> features;
};

TEST(Signals, AllocatesNothingWhenStepping) {
  const auto table = fixture_table();
  Signals signals(load_signals((kFixtures / "example.toml").string(), table), 100, kEachSet);
  Inputs in(table);
  std::vector<SignalState> out(table.signals.size());
  CountAllocations counted;
  for (std::uint64_t set = 0; set < 2000; ++set) {
    in.keypoints[set % in.keypoints.size()].x += 3.0f;  // something moves
    in.keypoints[(set * 7) % in.keypoints.size()].likelihood = set % 3 ? 1.0f : 0.1f;
    in.status[set % message::kSlots] = static_cast<std::uint8_t>(set % 7);
    in.features[set % in.features.size()] = set % 11 ? -20.0f : std::numeric_limits<float>::quiet_NaN();
    signals.step(set, in.keypoints, std::span<const std::uint8_t, message::kSlots>(in.status), {}, in.features, out);
  }
  EXPECT_EQ(counted.count(), 0U);
}

TEST(Signals, AHoldAGapAndTheLowestReason) {
  const auto table = fixture_table();
  const SignalSet set = load_signals((kFixtures / "example.toml").string(), table);
  Signals signals(set, 100, kEachSet);  // hand_up_left: on after 30 ms (3 sets), off after 50 ms (5 sets)
  Inputs in(table);
  const std::size_t hand = set.rules[0].keypoints[0];
  std::vector<SignalState> out(table.signals.size());
  const auto step = [&](std::uint64_t s) {
    signals.step(s, in.keypoints, std::span<const std::uint8_t, message::kSlots>(in.status), {}, in.features, out);
    return out[0];
  };
  in.keypoints[hand] = {40.0f, 10.0f, 1.0f};  // inside its polygon from set 0
  EXPECT_EQ(step(0).state, 0);
  EXPECT_EQ(step(2).state, 0);
  EXPECT_EQ(step(3).state, 1);
  EXPECT_EQ(out[0].changes, 1);
  in.keypoints[hand].likelihood = 0.1f;  // below its floor: a gap
  EXPECT_EQ(step(4).state, 2);
  EXPECT_EQ(out[0].why, 7);
  EXPECT_EQ(out[0].changes, 2);  // the "on" ended
  in.status[2] = 2;  // and the camera lost, at once
  EXPECT_EQ(step(5).why, 1);
  in.status[2] = 6;  // blocked: said as itself, though the keypoint is not measured
  EXPECT_EQ(step(5).state, 2);
  EXPECT_EQ(out[0].why, 10);
  in.status[2] = 0;
  in.keypoints[hand].likelihood = 1.0f;
  EXPECT_EQ(step(6).state, 0);  // the hold starts over
  EXPECT_EQ(step(8).state, 0);
  EXPECT_EQ(step(9).state, 1);
  EXPECT_EQ(out[0].changes, 3);
}

TEST(Signals, ASetNotDueKeepsTheStateTheReasonAndTheHold) {
  const auto table = fixture_table();
  const SignalSet set = load_signals((kFixtures / "example.toml").string(), table);
  Signals signals(set, 100, kEachSet);  // hand_up_left: on after 30 ms (3 sets), off after 50 ms (5 sets)
  Inputs in(table);
  const std::size_t hand = set.rules[0].keypoints[0];
  std::vector<SignalState> out(table.signals.size());
  const auto step = [&](std::uint64_t s, std::uint8_t status) {
    in.status[2] = status;
    const float nan = std::numeric_limits<float>::quiet_NaN();
    in.keypoints[hand] = status == 0 ? Keypoint{40.0f, 10.0f, 1.0f} : Keypoint{nan, nan, 0.0f};
    signals.step(s, in.keypoints, std::span<const std::uint8_t, message::kSlots>(in.status), {}, in.features, out);
    return out[0];
  };
  const auto is = [](const SignalState& s, int state, int why, int changes) {
    return s.state == state && s.why == why && s.changes == changes;
  };
  EXPECT_TRUE(is(step(1, 5), 2, 1, 0));  // no picture yet: never "off"
  EXPECT_TRUE(is(step(2, 0), 0, 0, 0));
  EXPECT_TRUE(is(step(3, 5), 0, 0, 0));
  EXPECT_TRUE(is(step(4, 0), 0, 0, 0));
  EXPECT_TRUE(is(step(5, 5), 0, 0, 0));  // 3 sets have passed, but nothing is judged in this one
  EXPECT_TRUE(is(step(6, 0), 1, 0, 1));
  EXPECT_TRUE(is(step(7, 5), 1, 0, 1));
  EXPECT_TRUE(is(step(8, 1), 2, 1, 2));  // due and missing
  EXPECT_TRUE(is(step(9, 5), 2, 1, 2));
  signals.reset();
  EXPECT_TRUE(is(step(1, 5), 2, 1, 0));
}

TEST(Signals, ASpeedWithNoPictureInItsWindowIsNotMeasured) {
  const auto table = fixture_table();
  const SignalSet set = load_signals((kFixtures / "example.toml").string(), table);
  std::size_t moving = 0;
  while (moving < set.rules.size() && set.rules[moving].kind != RuleKind::moving) ++moving;
  ASSERT_LT(moving, set.rules.size());
  const Rule& rule = set.rules[moving];
  const auto window = static_cast<std::uint64_t>(std::ceil(rule.window_ms / 10));  // sets at 100/s
  Signals signals(set, 100, kEachSet);
  Inputs in(table);
  std::vector<SignalState> out(table.signals.size());
  const auto step = [&](std::uint64_t s, std::uint8_t status) {
    in.status[static_cast<std::size_t>(rule.slot)] = status;
    signals.step(s, in.keypoints, std::span<const std::uint8_t, message::kSlots>(in.status), {}, in.features, out);
    return std::pair<int, int>(out[moving].state, out[moving].why);
  };
  const auto is = [](int state, int why) { return std::pair<int, int>(state, why); };
  EXPECT_EQ(step(0, 0), is(2, 1));  // the first picture
  EXPECT_EQ(step(1, 0), is(0, 0));
  for (std::uint64_t s = 2; s < 2 + window; ++s) EXPECT_EQ(step(s, 3), is(2, 2));
  EXPECT_EQ(step(2 + window, 0), is(2, 2));  // the whole window lost: the lamp's reason
  EXPECT_EQ(step(3 + window, 0), is(0, 0));
  EXPECT_EQ(step(4 + 2 * window, 0), is(2, 1));  // sets that never came give no reason of their own
  signals.reset();
  EXPECT_EQ(step(5 + 2 * window, 0), is(2, 1));
}

TEST(Signals, RefusesARateThatIsNotAboveZero) {
  const auto table = fixture_table();
  const SignalSet set = load_signals((kFixtures / "example.toml").string(), table);
  EXPECT_THROW(Signals(set, 0, kEachSet), std::invalid_argument);
}

}  // namespace
