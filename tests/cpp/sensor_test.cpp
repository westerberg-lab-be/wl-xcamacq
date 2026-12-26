// A sensor's file and the time code's test (include/xspectator/sensor.hpp, docs/contracts/beats-and-breaths.md).

#include <gtest/gtest.h>

#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <limits>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include "allocations.hpp"
#include "xspectator/sensor.hpp"

using namespace xspectator;

namespace {

namespace fs = std::filesystem;
const std::string kSensors = XSPECTATOR_TESTS "/../sensors/";
const std::vector<std::string> kKeys = {"name",        "gain",         "zeros_hz",  "poles_hz",
                                        "delay_ms",    "delay_error_ms", "band_low_hz", "band_high_hz",
                                        "volts_low",   "volts_high"};
const std::vector<std::pair<std::string, std::string>> kGood = {
    {"name", "\"s\""},     {"gain", "2"},          {"zeros_hz", "[0, 40.5]"}, {"poles_hz", "[1.5, 3]"}, {"delay_ms", "0"},
    {"delay_error_ms", "4"},
    {"band_low_hz", "1"},  {"band_high_hz", "10"}, {"volts_low", "0.3"},      {"volts_high", "5"}};

class SensorFile : public testing::Test {
 protected:
  void SetUp() override {
    const std::string test = testing::UnitTest::GetInstance()->current_test_info()->name();
    path_ = fs::path(testing::TempDir()) / ("xspectator-" + test + ".toml");
  }
  void TearDown() override { fs::remove(path_); }

  /// The good file with `key` left out, or set to `value`, or added.
  void write(const std::string& key = {}, const std::string& value = {}) {
    std::ofstream out(path_);
    bool there = false;
    for (const auto& [k, v] : kGood) {
      if (k == key) there = true;
      if (k != key) {
        out << k << " = " << v << "\n";
      } else if (!value.empty()) {
        out << k << " = " << value << "\n";
      }
    }
    if (!there && !key.empty()) out << key << " = " << value << "\n";
  }
  std::string refused(const std::string& key = {}, const std::string& value = {}) {
    write(key, value);
    try {
      load_sensor(path_.string());
    } catch (const SensorError& e) {
      EXPECT_NE(std::string(e.what()).find(path_.string()), std::string::npos) << e.what();
      return e.key();
    }
    return "nothing";
  }

  fs::path path_;
};

TEST_F(SensorFile, EachValueLandsInItsPlace) {
  write();
  const SensorFacts f = load_sensor(path_.string());
  EXPECT_EQ(f.name, "s");
  EXPECT_EQ(f.gain, 2.0);
  EXPECT_EQ(f.zeros_hz, (std::vector<double>{0, 40.5}));
  EXPECT_EQ(f.poles_hz, (std::vector<double>{1.5, 3}));
  EXPECT_TRUE(f.pole_pairs_hz.empty());  // the keys that may be left out
  EXPECT_FALSE(f.delay_out_ms.has_value() || f.delay_out_error_ms.has_value());
  EXPECT_EQ(f.delay_ms, 0.0);
  EXPECT_EQ(f.delay_error_ms, 4.0);
  EXPECT_EQ(f.band_low_hz, 1.0);
  EXPECT_EQ(f.band_high_hz, 10.0);
  EXPECT_EQ(f.volts_low, 0.3);
  EXPECT_EQ(f.volts_high, 5.0);
}

TEST_F(SensorFile, AMissingKeyIsNamed) {
  for (const auto& key : kKeys) EXPECT_EQ(refused(key), key);
}

TEST_F(SensorFile, AnUnknownKeyIsNamed) { EXPECT_EQ(refused("color", "3"), "color"); }

TEST_F(SensorFile, ANegativeKeyIsNamed) {
  for (const auto& key : kKeys) {
    if (key == "name") continue;
    const bool list = key == "zeros_hz" || key == "poles_hz";
    EXPECT_EQ(refused(key, list ? "[1.0, -0.5]" : "-0.5"), key);
  }
}

TEST_F(SensorFile, AValueThatCannotBeIsNamed) {
  EXPECT_EQ(refused("name", "\"\""), "name");
  EXPECT_EQ(refused("gain", "0"), "gain");
  EXPECT_EQ(refused("gain", "\"2\""), "gain");
  EXPECT_EQ(refused("gain", "nan"), "gain");
  EXPECT_EQ(refused("poles_hz", "[0]"), "poles_hz");
  EXPECT_EQ(refused("poles_hz", "3"), "poles_hz");
  EXPECT_EQ(refused("delay_ms", "inf"), "delay_ms");
  EXPECT_EQ(refused("band_high_hz", "1"), "band_high_hz");
  EXPECT_EQ(refused("volts_high", "0.3"), "volts_high");
  EXPECT_EQ(refused("zeros_hz", "[]"), "nothing");
}

TEST_F(SensorFile, APairOfPolesHasARealPartBelow0AndAnImaginaryPartAbove0) {
  write("pole_pairs_hz", "[[-1.5, 2.25], [-3, 1]]");
  EXPECT_EQ(load_sensor(path_.string()).pole_pairs_hz, (std::vector<std::array<double, 2>>{{-1.5, 2.25}, {-3, 1}}));
  for (const char* wrong : {"[[1.5, 2.25]]", "[[0, 2.25]]", "[[-1.5, 0]]", "[[-1.5, -2.25]]", "[-1.5, 2.25]", "[[-1.5]]",
                            "[[-1.5, 2.25, 1]]", "[[-1.5, nan]]", "[[-inf, 1]]", "[[\"-1\", 1]]", "3"})
    EXPECT_EQ(refused("pole_pairs_hz", wrong), "pole_pairs_hz") << wrong;
  EXPECT_EQ(refused("pole_pairs_hz", "[]"), "nothing");
}

TEST_F(SensorFile, ABreathOutMayHaveADelayOfItsOwn) {
  write("delay_out_ms", "14.5");
  EXPECT_EQ(load_sensor(path_.string()).delay_out_ms, 14.5);
  EXPECT_FALSE(load_sensor(path_.string()).delay_out_error_ms.has_value());
  write("delay_out_error_ms", "30");
  EXPECT_EQ(load_sensor(path_.string()).delay_out_error_ms, 30.0);
  for (const char* key : {"delay_out_ms", "delay_out_error_ms"})
    for (const char* wrong : {"-1", "nan", "\"3\"", "[3]"}) EXPECT_EQ(refused(key, wrong), key) << wrong;
}

TEST_F(SensorFile, AFileThatIsNotThereOrNotTomlIsRefused) {
  EXPECT_THROW(load_sensor(path_.string()), SensorError);
  std::ofstream(path_) << "gain = = 2\n";
  EXPECT_THROW(load_sensor(path_.string()), SensorError);
}

TEST(SensorExamples, LoadAndSayThatNothingWasMeasured) {
  for (const char* name : {"example-pulse", "example-breath"}) {
    EXPECT_EQ(load_sensor(kSensors + name + ".toml").name, name);
    std::ifstream in(kSensors + name + ".toml");
    std::stringstream text;
    text << in.rdbuf();
    EXPECT_NE(text.str().find("NOTHING IN THIS FILE WAS MEASURED"), std::string::npos) << name;
  }
}

// The time code ------------------------------------------------------------------------------------------------------

constexpr double kRate = 1000;
constexpr double kQuiet = 100;  // ms, so 100 samples

std::vector<float> held(float volts, std::size_t n) { return std::vector<float>(n, volts); }

TEST(BarcodeAlive, barcode_alive_after_a_pulse_and_not_after_quiet) {
  BarcodeAlive b(kRate, kQuiet);
  EXPECT_FALSE(b.alive());
  b.block(held(0, 50));
  EXPECT_FALSE(b.alive());
  b.block(held(5, 1));
  EXPECT_TRUE(b.alive());
  b.block(held(5, 9));
  b.block(held(0, 1));  // the last crossing
  b.block(held(0, 99));
  EXPECT_TRUE(b.alive());
  b.block(held(0, 1));
  EXPECT_FALSE(b.alive());
  b.block(held(5, 1));  // and again
  EXPECT_TRUE(b.alive());
}

TEST(BarcodeAlive, ALineHeldHighIsQuietToo) {
  BarcodeAlive b(kRate, kQuiet);
  b.block(held(0, 5));
  b.block(held(5, 101));
  EXPECT_FALSE(b.alive());
}

TEST(BarcodeAlive, TheNoiseOfALineWithNoCodeIsNotOne) {
  std::vector<float> noise;
  for (int i = 0; i < 5000; ++i) noise.push_back(0.2f * static_cast<float>(std::sin(0.314 * i)));  // 50 Hz hum
  BarcodeAlive never(kRate, kQuiet);
  for (const float v : noise) {
    never.block({&v, 1});
    ASSERT_FALSE(never.alive());
  }
  BarcodeAlive ran(kRate, kQuiet);  // the box goes off after a while
  for (int i = 0; i < 20; ++i) ran.block(held(i % 2 ? 5.0f : 0.0f, 5));
  EXPECT_TRUE(ran.alive());
  ran.block(noise);
  EXPECT_FALSE(ran.alive());
}

TEST(BarcodeAlive, ASpikeDoesNotHideTheCodeForGood) {
  BarcodeAlive b(kRate, kQuiet);
  b.block(held(-10, 1));  // from here the middle of the range is -2.5 V, which the code never crosses
  for (int i = 0; i < 60; ++i) b.block(held(i % 2 ? 5.0f : 0.0f, 5));
  EXPECT_TRUE(b.alive());
}

TEST(BarcodeAlive, SaysTheSameHoweverTheBlocksAreCut) {
  std::vector<float> line = held(0, 30);
  for (int i = 0; i < 9; ++i) line.insert(line.end(), 7, i % 2 ? 0.0f : 4.8f);
  line.insert(line.end(), 93, 4.8f);  // with the last seven, 99 samples after the crossing
  BarcodeAlive whole(kRate, kQuiet), cut(kRate, kQuiet);
  whole.block(line);
  for (const float v : line) cut.block({&v, 1});
  EXPECT_TRUE(whole.alive());
  EXPECT_TRUE(cut.alive());
  whole.block(held(4.8f, 1));
  cut.block(held(4.8f, 1));
  EXPECT_FALSE(whole.alive());
  EXPECT_FALSE(cut.alive());
}

TEST(BarcodeAlive, AVoltThatIsNoNumberIsQuiet) {
  BarcodeAlive b(kRate, kQuiet);
  b.block(held(0, 5));
  b.block(held(5, 1));
  b.block(held(std::numeric_limits<float>::quiet_NaN(), 100));
  EXPECT_FALSE(b.alive());
  b.block(held(0, 1));
  b.block(held(5, 1));
  EXPECT_TRUE(b.alive());
}

TEST(BarcodeAlive, AllocatesNothingAndRefusesSettingsThatAreNotAbove0) {
  BarcodeAlive b(kRate, kQuiet);
  const std::vector<float> line = held(1, 5000);
  CountAllocations counted;
  b.block(line);
  EXPECT_EQ(counted.count(), 0U);
  EXPECT_THROW(BarcodeAlive(0, kQuiet), std::invalid_argument);
  EXPECT_THROW(BarcodeAlive(kRate, 0), std::invalid_argument);
  EXPECT_THROW(BarcodeAlive(kRate, std::numeric_limits<double>::quiet_NaN()), std::invalid_argument);
}

}  // namespace
