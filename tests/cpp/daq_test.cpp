// The acquisition card (include/xspectator/daq.hpp): wl-xeyes' camera suite's cases over SimDaq and FileDaq, the card's
// file, and Sound's discipline (nothing allocated once made). The Python tests (tests/test_sound.py) hold Sound's
// numbers to the judge through tests/cpp/replay.cpp.

#include <gtest/gtest.h>

#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "allocations.hpp"
#include "xspectator/daq.hpp"
#include "xspectator/sound.hpp"

using namespace std::chrono_literals;
using namespace xspectator;
using namespace xspectator::daq;

namespace {

namespace fs = std::filesystem;
using Columns = decltype(DaqFacts::column);
const std::string kExample = XSPECTATOR_TESTS "/../daq/example.toml";
constexpr std::uint32_t kFrames = 10;  // a block's, in these tests

DaqFacts test_facts() {
  DaqFacts f;
  f.name = "test";
  f.rate_hz = 1000;
  f.volts_min = -10;
  f.volts_max = 10;
  f.column = {2, 0, 3, 1};  // MIC third in a frame, MIC2 first, ACC fourth, BARCODE_RAW second
  return f;
}

/// The same card with all seven inputs: GROUND, PULSE, MIC2, BREATH, BARCODE_RAW, MIC, ACC.
DaqFacts wide_facts() {
  DaqFacts f = test_facts();
  f.column = {5, 2, 6, 4, 1, 3};
  f.ground = 0;
  return f;
}
constexpr const char* kWideList = R"(["GROUND","PULSE","MIC2","BREATH","BARCODE_RAW","MIC","ACC"])";
constexpr std::size_t kFour = 4;  // the channels every card has: `test_facts`' width

float value(std::uint64_t frame, std::size_t column) { return static_cast<float>(frame) + 0.125f * static_cast<float>(column); }

std::vector<float> block_of(std::uint64_t first, std::uint32_t frames, std::size_t width = kFour) {
  std::vector<float> b;
  for (std::uint64_t j = first; j < first + frames; ++j)
    for (std::size_t c = 0; c < width; ++c) b.push_back(value(j, c));
  return b;
}

struct Folder {
  Folder() : path(fs::temp_directory_path() / ("xspectator-daq-" + std::to_string(::testing::UnitTest::GetInstance()->random_seed()) + "-" + std::to_string(reinterpret_cast<std::uintptr_t>(this)))) {
    fs::create_directories(path);
  }
  ~Folder() { fs::remove_all(path); }
  fs::path path;
};

void write_text(const fs::path& p, const std::string& text) { std::ofstream(p) << text; }

/// A card's data file of `frames` frames, as the contract lays it out.
void write_data(const fs::path& p, std::uint64_t frames, std::uint32_t block, std::int64_t start_ns, std::int64_t lag_ns,
                const std::string& header_override = {}, std::size_t width = kFour) {
  const std::string header = !header_override.empty() ? header_override
      : R"({"name":"test","rate_hz":1000.0,"volts":[-10.0,10.0],"channels":["MIC2","BARCODE_RAW","MIC","ACC"],)"
        R"("block_frames":)" + std::to_string(block) + R"(,"start_ns":)" + std::to_string(start_ns) +
        R"(,"lag_ns":)" + std::to_string(lag_ns) + "}";
  std::ofstream out(p, std::ios::binary);
  const std::uint16_t version = 2, reserved = 0;
  const auto length = static_cast<std::uint32_t>(header.size());
  out.write("XSDQ", 4);
  out.write(reinterpret_cast<const char*>(&version), 2);
  out.write(reinterpret_cast<const char*>(&reserved), 2);
  out.write(reinterpret_cast<const char*>(&length), 4);
  out << header;
  const auto samples = block_of(0, static_cast<std::uint32_t>(frames), width);
  out.write(reinterpret_cast<const char*>(samples.data()), static_cast<std::streamsize>(samples.size() * sizeof(float)));
}

std::string said(const Next& next) {
  if (std::holds_alternative<Block>(next)) return "a block";
  if (std::holds_alternative<Waited>(next)) return "waited";
  if (const auto* l = std::get_if<Lost>(&next)) return std::string(l->why);
  return std::string(std::get<Ended>(next).why);
}

template <typename F>
std::string error_of(F f) {
  try {
    f();
  } catch (const DaqError& e) {
    return e.what();
  }
  return "";
}

class Source {
 public:
  virtual ~Source() = default;
  virtual Daq& daq() = 0;
  virtual std::string end() = 0;
};

class SimSource final : public Source {
 public:
  explicit SimSource(int count) {
    std::vector<std::vector<float>> blocks;
    for (int n = 0; n < count; ++n) blocks.push_back(block_of(static_cast<std::uint64_t>(n) * kFrames, kFrames));
    Faults faults;
    faults.die_at = static_cast<std::uint64_t>(count);
    daq_ = std::make_unique<SimDaq>(test_facts(), std::move(blocks), faults);
  }
  Daq& daq() override { return *daq_; }
  std::string end() override { return "lost: the simulated card died, as asked"; }

 private:
  std::unique_ptr<SimDaq> daq_;
};

class FileSource final : public Source {
 public:
  explicit FileSource(int count) {
    write_data(folder_.path / "card.xsdq", static_cast<std::uint64_t>(count) * kFrames, kFrames, 0, 0);
    daq_ = std::make_unique<FileDaq>((folder_.path / "card.xsdq").string());
  }
  Daq& daq() override { return *daq_; }
  std::string end() override { return "ended: the end of the file"; }

 private:
  Folder folder_;
  std::unique_ptr<FileDaq> daq_;
};

struct BackEnd {
  const char* name;
  std::unique_ptr<Source> (*make)(int);
  friend std::ostream& operator<<(std::ostream& out, const BackEnd& b) { return out << b.name; }
};

class EveryCard : public testing::TestWithParam<BackEnd> {
 protected:
  void start(int count) {
    source = GetParam().make(count);
    daq().open();
    daq().arm();
  }
  Daq& daq() { return source->daq(); }

  /// Takes blocks 0 to count - 1, each whole and in its place.
  void take(int count) {
    for (int n = 0; n < count; ++n) {
      const Next next = daq().next(1s);
      const auto* b = std::get_if<Block>(&next);
      ASSERT_NE(b, nullptr) << said(next) << " in place of block " << n;
      const auto first = static_cast<std::uint64_t>(n) * kFrames;
      EXPECT_EQ(b->index, static_cast<std::uint64_t>(n));
      EXPECT_EQ(b->first_sample, first);
      EXPECT_EQ(b->frames, kFrames);
      EXPECT_EQ(b->arrived_ns, sample_ns(first + kFrames - 1, 1000));
      const auto wanted = block_of(first, kFrames);
      EXPECT_TRUE(std::equal(b->samples.begin(), b->samples.end(), wanted.begin(), wanted.end())) << n;
    }
  }

  std::unique_ptr<Source> source;
};

TEST_P(EveryCard, GivesItsBlocksInOrderThenTheEndForGood) {
  start(7);
  take(7);
  for (int n = 0; n < 3; ++n) EXPECT_EQ(said(daq().next(1s)), source->end());
  daq().stop();
  EXPECT_EQ(said(daq().next(1s)), "ended: stopped");
}

TEST_P(EveryCard, StopsTwiceAndHasNothingAfter) {
  start(5);
  take(2);
  daq().stop();
  EXPECT_EQ(said(daq().next(1s)), "ended: stopped");
  daq().stop();
  EXPECT_EQ(said(daq().next(1s)), "ended: stopped");
}

TEST_P(EveryCard, StartsOverWhenOpenedAgain) {
  start(5);
  take(3);
  daq().stop();
  daq().open();
  EXPECT_EQ(said(daq().next(1s)), "ended: not armed");
  daq().arm();
  take(5);
}

TEST_P(EveryCard, IsOpenedThenArmedAndSaysSoOtherwise) {
  source = GetParam().make(1);
  EXPECT_EQ(said(daq().next(1s)), "ended: not armed");
  EXPECT_NE(error_of([&] { daq().arm(); }).find("not open"), std::string::npos);
  daq().open();
  EXPECT_NE(error_of([&] { daq().open(); }).find("already open"), std::string::npos);
  EXPECT_EQ(said(daq().next(1s)), "ended: not armed");
  daq().arm();
  EXPECT_NE(error_of([&] { daq().arm(); }).find("already armed"), std::string::npos);
  EXPECT_NE(error_of([&] { daq().open(); }).find("already open"), std::string::npos);
  daq().stop();
  EXPECT_NE(error_of([&] { daq().arm(); }).find("not open"), std::string::npos);
}

TEST_P(EveryCard, SaysItsFacts) {
  source = GetParam().make(1);
  EXPECT_EQ(daq().facts(), test_facts());
}

TEST_P(EveryCard, AllocatesNothingAfterArm) {
  source = GetParam().make(200);
  daq().open();
  daq().arm();
  std::size_t blocks = 0, samples = 0;
  {
    CountAllocations counted;
    while (blocks < 200) {
      const Next next = daq().next(1s);
      const auto* b = std::get_if<Block>(&next);
      if (!b) break;
      ++blocks;
      samples += b->samples.size();
    }
    daq().next(0ns);
    daq().stop();
    EXPECT_EQ(counted.count(), 0U);
  }
  EXPECT_EQ(blocks, 200U);
  EXPECT_EQ(samples, 200U * kFrames * kFour);
}

INSTANTIATE_TEST_SUITE_P(
    Cards, EveryCard,
    testing::Values(BackEnd{"Simulated", [](int n) -> std::unique_ptr<Source> { return std::make_unique<SimSource>(n); }},
                    BackEnd{"Played", [](int n) -> std::unique_ptr<Source> { return std::make_unique<FileSource>(n); }}),
    [](const auto& info) { return info.param.name; });

// SimDaq -------------------------------------------------------------------------------------------------------------

std::vector<std::uint64_t> indices(Daq& d, int count) {
  std::vector<std::uint64_t> out;
  for (int n = 0; n < count; ++n) {
    const Next next = d.next(1s);
    if (const auto* b = std::get_if<Block>(&next)) out.push_back(b->index);
  }
  return out;
}

TEST(SimDaq, GoesRoundItsBlocksAndCountsOn) {
  SimDaq d(test_facts(), {block_of(0, kFrames), block_of(kFrames, kFrames)});
  d.open();
  d.arm();
  d.next(1s);
  d.next(1s);
  const Next third = d.next(1s);
  const auto* b = std::get_if<Block>(&third);
  ASSERT_NE(b, nullptr);
  EXPECT_EQ(b->index, 2U);
  EXPECT_EQ(b->first_sample, 2U * kFrames);
  EXPECT_EQ(b->samples[0], value(0, 0));  // block 0's samples again
  EXPECT_EQ(b->arrived_ns, sample_ns(3 * kFrames - 1, 1000));
}

TEST(SimDaq, DropsTheBlocksAskedFor) {
  Faults faults;
  faults.drop_every = 3;
  SimDaq d(test_facts(), {block_of(0, kFrames)}, faults);
  d.open();
  d.arm();
  EXPECT_EQ(indices(d, 6), (std::vector<std::uint64_t>{0, 1, 3, 4, 6, 7}));
}

TEST(SimDaq, FreezesWhenAskedWithoutAWord) {
  Faults faults;
  faults.freeze_at = 2;
  SimDaq d(test_facts(), {block_of(0, kFrames)}, faults);
  d.open();
  d.arm();
  EXPECT_EQ(indices(d, 2), (std::vector<std::uint64_t>{0, 1}));
  for (int n = 0; n < 3; ++n) EXPECT_EQ(said(d.next(1s)), "waited");
}

TEST(SimDaq, AStatedDelayIsInTheArrival) {
  DaqFacts facts = test_facts();
  facts.delay_ms = 2.5;
  SimDaq d(facts, {block_of(0, kFrames)});
  d.open();
  d.arm();
  const Next next = d.next(1s);
  EXPECT_EQ(std::get<Block>(next).arrived_ns, sample_ns(kFrames - 1, 1000) + 2'500'000);
}

TEST(SimDaq, RefusesBlocksThatAreNotWholeFrames) {
  EXPECT_THROW(SimDaq(test_facts(), {std::vector<float>(5, 0.0f)}), DaqError);
  EXPECT_THROW(SimDaq(test_facts(), {}), DaqError);
}

// FileDaq ------------------------------------------------------------------------------------------------------------

TEST(FileDaq, PlacesEachBlockAsTheContractSaysAndCutsTheLastShort) {
  Folder folder;
  write_data(folder.path / "card.xsdq", 25, 10, 1'000'000'000, 3'000'000);
  FileDaq d((folder.path / "card.xsdq").string());
  EXPECT_EQ(d.frames(), 25U);
  EXPECT_EQ(d.block_frames(), 10U);
  d.open();
  d.arm();
  std::vector<std::uint32_t> frames;
  for (int n = 0; n < 3; ++n) {
    const Next next = d.next(1s);
    const auto& b = std::get<Block>(next);
    frames.push_back(b.frames);
    EXPECT_EQ(b.arrived_ns, 1'000'000'000 + 3'000'000 + sample_ns(b.first_sample + b.frames - 1, 1000));
  }
  EXPECT_EQ(frames, (std::vector<std::uint32_t>{10, 10, 5}));
  EXPECT_EQ(said(d.next(1s)), "ended: the end of the file");
}

TEST(FileDaq, AFileItCannotPlayIsRefusedByName) {
  Folder folder;
  const auto key_of = [&](const std::string& name) {
    try {
      FileDaq d((folder.path / name).string());
    } catch (const DaqError& e) {
      return e.key();
    }
    return std::string("nothing");
  };
  write_data(folder.path / "good.xsdq", 4, 2, 0, 0);
  std::string bytes;
  {
    std::ifstream in(folder.path / "good.xsdq", std::ios::binary);
    bytes.assign(std::istreambuf_iterator<char>(in), {});
  }
  std::ofstream(folder.path / "magic.xsdq", std::ios::binary) << "Y" + bytes.substr(1);
  std::ofstream(folder.path / "cut.xsdq", std::ios::binary) << bytes.substr(0, bytes.size() - 3);
  std::ofstream(folder.path / "version.xsdq", std::ios::binary) << bytes.substr(0, 4) + '\x01' + bytes.substr(5);  // four floats a frame, always
  write_data(folder.path / "lag.xsdq", 4, 2, 0, 0,
             R"({"name":"t","rate_hz":1000.0,"volts":[-10.0,10.0],"channels":["MIC","MIC2","ACC","BARCODE_RAW"],"block_frames":2,"start_ns":0})");
  write_data(folder.path / "channels.xsdq", 4, 2, 0, 0,
             R"({"name":"t","rate_hz":1000.0,"volts":[-10.0,10.0],"channels":["MIC","MIC","ACC","BARCODE_RAW"],"block_frames":2,"start_ns":0,"lag_ns":0})");
  EXPECT_EQ(key_of("good.xsdq"), "nothing");
  EXPECT_EQ(key_of("magic.xsdq"), "magic");
  EXPECT_EQ(key_of("cut.xsdq"), "samples");
  EXPECT_EQ(key_of("version.xsdq"), "version");
  EXPECT_EQ(key_of("lag.xsdq"), "lag_ns");
  EXPECT_EQ(key_of("channels.xsdq"), "channels");
}

TEST(FileDaq, SevenChannelsPlayBackTheSameVolts) {
  Folder folder;
  const std::string header = R"({"name":"test","rate_hz":1000.0,"volts":[-10.0,10.0],"channels":)" + std::string(kWideList) +
                             R"(,"block_frames":10,"start_ns":0,"lag_ns":0})";
  write_data(folder.path / "wide.xsdq", 25, 10, 0, 0, header, 7);
  FileDaq d((folder.path / "wide.xsdq").string());
  EXPECT_EQ(d.facts(), wide_facts());
  EXPECT_EQ(d.facts().width(), 7U);
  EXPECT_EQ(d.frames(), 25U);
  d.open();
  d.arm();
  std::vector<float> played;
  for (Next next = d.next(1s); std::holds_alternative<Block>(next); next = d.next(1s)) {
    const auto& b = std::get<Block>(next);
    EXPECT_EQ(b.samples.size(), b.frames * std::size_t{7});
    played.insert(played.end(), b.samples.begin(), b.samples.end());
  }
  EXPECT_EQ(played, block_of(0, 25, 7));
}

TEST(SimDaq, SevenChannelsPlayBackTheSameVolts) {
  SimDaq d(wide_facts(), {block_of(0, kFrames, 7)});
  d.open();
  d.arm();
  const Next next = d.next(1s);
  const auto* b = std::get_if<Block>(&next);
  ASSERT_NE(b, nullptr);
  EXPECT_EQ(b->frames, kFrames);
  EXPECT_EQ(std::vector<float>(b->samples.begin(), b->samples.end()), block_of(0, kFrames, 7));
  EXPECT_THROW(SimDaq(wide_facts(), {block_of(0, kFrames)}), DaqError);  // 40 floats are no whole frames of seven
  EXPECT_THROW(SimDaq(DaqFacts{}, {block_of(0, kFrames)}), DaqError);    // a card with no channels
}

// The card's file ----------------------------------------------------------------------------------------------------

TEST(DaqFile, EachValueLandsInItsPlace) {
  const DaqFacts f = load_daq(kExample);
  EXPECT_EQ(f.name, "example");
  EXPECT_EQ(f.rate_hz, 50000.0);
  EXPECT_EQ(f.volts_min, -10.0);
  EXPECT_EQ(f.volts_max, 10.0);
  EXPECT_EQ(f.column, (Columns{0, 1, 2, 3}));
  EXPECT_FALSE(f.delay_ms.has_value());
}

TEST(DaqFile, AMissingOrWrongKeyIsNamed) {
  Folder folder;
  const std::string good = "name = \"c\"\nrate_hz = 1000\nvolts = [-5.0, 5.0]\n"
                           "channels = [\"ACC\", \"MIC\", \"MIC2\", \"BARCODE_RAW\"]\n";
  const auto key_of = [&](const std::string& text) {
    write_text(folder.path / "card.toml", text);
    try {
      load_daq((folder.path / "card.toml").string());
    } catch (const DaqError& e) {
      return e.key();
    }
    return std::string("nothing");
  };
  EXPECT_EQ(key_of(good), "nothing");
  EXPECT_EQ(load_daq((folder.path / "card.toml").string()).column, (Columns{1, 2, 0, 3}));
  for (const char* key : {"name", "rate_hz", "volts", "channels"}) {
    std::string text;
    std::istringstream lines(good);
    for (std::string line; std::getline(lines, line);)
      if (line.rfind(key + std::string(" ="), 0) != 0) text += line + "\n";
    EXPECT_EQ(key_of(text), key) << key;
  }
  EXPECT_EQ(key_of(good + "delay_ms = -1\n"), "delay_ms");
  EXPECT_EQ(key_of(good + "gain = 2\n"), "gain");
  EXPECT_EQ(key_of("name = \"c\"\nrate_hz = 0\nvolts = [-5.0, 5.0]\nchannels = [\"ACC\", \"MIC\", \"MIC2\", \"BARCODE_RAW\"]\n"),
            "rate_hz");
  EXPECT_EQ(key_of("name = \"c\"\nrate_hz = 1000\nvolts = [5.0, -5.0]\nchannels = [\"ACC\", \"MIC\", \"MIC2\", \"BARCODE_RAW\"]\n"),
            "volts");
  EXPECT_EQ(key_of("name = \"c\"\nrate_hz = 1000\nvolts = [-5.0, 5.0]\nchannels = [\"ACC\", \"MIC\", \"MIC\", \"BARCODE_RAW\"]\n"),
            "channels");
  EXPECT_EQ(key_of(good + "delay_ms = 1.5\n"), "nothing");
  EXPECT_EQ(load_daq((folder.path / "card.toml").string()).delay_ms, 1.5);
}

TEST(DaqFile, ACardWithThePulseOrTheBreathReachesBelowNotMeasured) {
  Folder folder;
  const auto key_of = [&](const std::string& low, const std::string& more) {
    write_text(folder.path / "card.toml", "name = \"c\"\nrate_hz = 1000\nvolts = [" + low +
                                              ", 5.0]\nchannels = [\"MIC\", \"MIC2\", \"ACC\", \"BARCODE_RAW\"" + more + "]\n");
    try {
      load_daq((folder.path / "card.toml").string());
    } catch (const DaqError& e) {
      return e.key();
    }
    return std::string("nothing");
  };
  for (const char* more : {", \"PULSE\"", ", \"BREATH\""}) {
    EXPECT_EQ(key_of("-5.0", more), "volts") << more;
    EXPECT_EQ(key_of("-5.1", more), "nothing") << more;
  }
  EXPECT_EQ(key_of("-5.0", ""), "nothing");
}

TEST(DaqFile, ACardHasTheFourAndAnyOfTheNew) {
  Folder folder;
  const auto facts = [&](const std::string& channels) {
    write_text(folder.path / "card.toml", "name = \"c\"\nrate_hz = 1000\nvolts = [-10.0, 10.0]\nchannels = " + channels + "\n");
    return load_daq((folder.path / "card.toml").string());
  };
  const auto key_of = [&](const std::string& channels) {
    try {
      facts(channels);
    } catch (const DaqError& e) {
      return e.key();
    }
    return std::string("nothing");
  };
  const std::string four = R"("MIC", "MIC2", "ACC", "BARCODE_RAW")";
  DaqFacts f = facts("[" + four + "]");
  EXPECT_EQ(f.width(), 4U);
  EXPECT_FALSE(f.column[static_cast<std::size_t>(Channel::pulse)].has_value());
  f = facts("[" + four + R"(, "BREATH"])");
  EXPECT_EQ(f.width(), 5U);
  EXPECT_EQ(f.column, (Columns{0, 1, 2, 3, std::nullopt, 4}));
  f = facts(R"(["PULSE", )" + four + R"(, "BREATH"])");
  EXPECT_EQ(f.width(), 6U);
  EXPECT_EQ(f.column, (Columns{1, 2, 3, 4, 0, 5}));
  EXPECT_FALSE(f.ground.has_value());
  f = facts(R"(["GROUND", "PULSE", )" + four + "]");
  EXPECT_EQ(f.width(), 6U);
  EXPECT_EQ(f.ground, std::uint8_t{0});
  EXPECT_EQ(f.column, (Columns{2, 3, 4, 5, 1}));
  EXPECT_EQ(facts(kWideList).column, wide_facts().column);

  EXPECT_EQ(key_of("[" + four + R"(, "PULSE", "PULSE"])"), "channels");
  EXPECT_EQ(key_of(R"(["GROUND", )" + four + R"(, "GROUND"])"), "channels");
  EXPECT_EQ(key_of(R"(["GROUND", )" + four + R"(, "PULSE"])"), "channels");  // GROUND is there for the pulse
  EXPECT_EQ(key_of(R"(["PULSE", "GROUND", )" + four + "]"), "channels");
  EXPECT_EQ(key_of(R"([)" + four + R"(, "GROUND"])"), "channels");
  EXPECT_EQ(key_of(R"(["MIC", "MIC2", "ACC", "PULSE"])"), "channels");
  EXPECT_EQ(key_of("[" + four + R"(, "EKG"])"), "channels");
  EXPECT_EQ(key_of("[" + four + ", 4]"), "channels");
  EXPECT_EQ(key_of("[]"), "channels");
}

TEST(DaqFile, WhenEachChannelIsReadIsByItsPlaceInTheList) {
  DaqFacts f = wide_facts();
  f.rate_hz = 4000;  // a frame of 250 us, seven inputs in it: tests/test_sound.py holds Python to the same numbers
  EXPECT_EQ(f.offset_ns(Channel::pulse), 35'714);
  EXPECT_EQ(f.offset_ns(Channel::acc), 214'285);
  f = test_facts();
  f.rate_hz = 4000;
  EXPECT_EQ(f.offset_ns(Channel::mic2), 0);
  EXPECT_EQ(f.offset_ns(Channel::mic), 125'000);
  EXPECT_FALSE(f.offset_ns(Channel::pulse).has_value());
}

// Sound's discipline -------------------------------------------------------------------------------------------------

SoundSettings settings() {
  SoundSettings s;
  s.window_ms = 10;
  s.band1 = std::array<double, 2>{100, 400};
  s.shaking_high_pass_hz = 5;
  s.sentinel_tolerance_v = 0.05;
  s.sentinel_hold_ms = 20;
  return s;
}

TEST(Sound, AllocatesNothingOnceMade) {
  DaqFacts facts = test_facts();
  facts.column = {0, 1, 2, 3};
  Sound sound(facts, settings());
  std::vector<float> samples(kFrames * kFour, 0.01f);
  std::array<float, kFeatures> out{};
  CountAllocations counted;
  for (std::uint64_t n = 0; n < 500; ++n) {
    sound.block(Block{n, n * kFrames, sample_ns(n * kFrames + kFrames - 1, 1000), kFrames, samples});
    if (n > 5) sound.features(n, sample_ns(n * kFrames - 40, 1000), sample_ns(n * kFrames - 38, 1000), out);
  }
  EXPECT_EQ(counted.count(), 0U);
  EXPECT_FALSE(std::isnan(out[0]));
}

TEST(Sound, AWindowNotYetCoveredIsNotMeasured) {
  DaqFacts facts = test_facts();
  facts.column = {0, 1, 2, 3};
  Sound sound(facts, settings());
  std::vector<float> samples(kFrames * kFour, 0.01f);
  std::array<float, kFeatures> out{};
  sound.features(0, 0, 2'000'000, out);
  EXPECT_TRUE(std::isnan(out[0]));  // nothing came yet
  for (std::uint64_t n = 0; n < 3; ++n) sound.block(Block{n, n * kFrames, sample_ns(n * kFrames + kFrames - 1, 1000), kFrames, samples});
  sound.features(0, 25'000'000, 27'000'000, out);  // reaches past the newest sample (29 ms) with its 10 ms
  EXPECT_TRUE(std::isnan(out[0]));
  sound.features(0, 12'000'000, 14'000'000, out);
  EXPECT_NEAR(out[0], 20 * std::log10(0.01), 1e-4);
}

TEST(Sound, IsTheSameBitForBitOnAWiderCard) {
  Sound four(test_facts(), settings()), seven(wide_facts(), settings());
  std::array<float, kFeatures> a{}, b{};
  std::size_t measured = 0;
  for (std::uint64_t n = 0; n < 60; ++n) {
    std::vector<float> narrow(kFrames * kFour), wide(kFrames * std::size_t{7}, 9.0f);
    for (std::size_t i = 0; i < kFrames; ++i)
      for (std::size_t c = 0; c < kFour; ++c) {
        const float v = 0.3f * static_cast<float>(std::sin(0.7 * static_cast<double>((n * kFrames + i) * (c + 1))));
        narrow.at(i * kFour + *test_facts().column.at(c)) = v;
        wide.at(i * 7 + *wide_facts().column.at(c)) = v;
      }
    const std::int64_t arrived = sample_ns(n * kFrames + kFrames - 1, 1000);
    four.block(Block{n, n * kFrames, arrived, kFrames, narrow});
    seven.block(Block{n, n * kFrames, arrived, kFrames, wide});
    four.features(n, arrived - 30'000'000, arrived - 28'000'000, a);
    seven.features(n, arrived - 30'000'000, arrived - 28'000'000, b);
    EXPECT_EQ(std::memcmp(a.data(), b.data(), sizeof a), 0) << n;
    if (!std::isnan(a[0])) ++measured;
  }
  EXPECT_GT(measured, 50U);
}

TEST(Sound, RefusesACardWithoutItsChannels) {
  DaqFacts facts = test_facts();
  facts.column[static_cast<std::size_t>(Channel::acc)].reset();
  EXPECT_THROW(Sound(facts, settings()), std::invalid_argument);
}

TEST(Sound, RefusesABandItsCardCannotGiveByName) {
  SoundSettings s = settings();
  s.band1 = std::array<double, 2>{100, 600};  // above 500 Hz, the test card's Nyquist frequency
  try {
    Sound sound(test_facts(), s);
    FAIL() << "taken";
  } catch (const std::invalid_argument& e) {
    EXPECT_NE(std::string(e.what()).find("sound.band1_high_hz"), std::string::npos) << e.what();
  }
}

}  // namespace
