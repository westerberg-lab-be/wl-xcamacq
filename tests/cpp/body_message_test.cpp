// The message of beats and breaths and the session's file (include/xspectator/body_message.hpp,
// docs/contracts/body-message.md). That both languages refuse the same is tests/test_body_message.py's.

#include <gtest/gtest.h>

#include <sys/resource.h>

#include <array>
#include <cmath>
#include <csignal>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>
#include <string>
#include <vector>

#include "allocations.hpp"
#include "xspectator/body_message.hpp"
#include "xspectator/sha256.hpp"

using namespace xspectator;
using namespace xspectator::bodymsg;

namespace {

namespace fs = std::filesystem;
using Bytes = std::vector<std::byte>;
constexpr std::int64_t kMs = 1'000'000;

Bytes bytes_of(const fs::path& path) {
  std::ifstream in(path, std::ios::binary);
  EXPECT_TRUE(in) << path;
  const std::string chars((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  Bytes out(chars.size());
  for (std::size_t i = 0; i < chars.size(); ++i) out[i] = static_cast<std::byte>(chars[i]);
  return out;
}

Bytes golden(const std::string& name) { return bytes_of(fs::path(XSPECTATOR_TESTS) / "golden" / "body-v1" / name); }

std::vector<Message> golden_messages() {
  const Bytes all = golden("messages.bin");
  std::vector<Message> out;
  for (std::size_t at = 0; at + kBytes <= all.size(); at += kBytes) {
    const auto m = decode(std::span(all).subspan(at, kBytes));
    EXPECT_TRUE(m) << at / kBytes;
    if (m) out.push_back(*m);
  }
  return out;
}

/// The golden file's header (tools/make_golden_body.py).
std::vector<SensorEntry> golden_sensors() {
  return {{BodySensor::pulse, "pulse \xC3\xA9.toml", sha256_hex("a pulse clip"), {90, 300, 0.2, 1, 60, 950, 100, 30, 4}},
          {BodySensor::breath, "breath.toml", sha256_hex("a breath probe"),
           {10.123456789, 90, 0.1 + 0.2, 1e-7, 200, 1234567 / 1024.0, 200, 12.5, 2}}};
}

/// A folder of the test's own, gone after it.
struct Folder {
  Folder() {
    std::string name = (fs::temp_directory_path() / "body-message-XXXXXX").string();
    EXPECT_NE(::mkdtemp(name.data()), nullptr);
    path = name;
  }
  ~Folder() { fs::remove_all(path); }
  fs::path path;
};

std::string refused(const std::string& path, const std::vector<SensorEntry>& sensors) {
  try {
    File file(path, sensors);
  } catch (const FileError& e) {
    return e.what();
  }
  return "";
}

BodyEvent beat(std::uint64_t number, std::int64_t found_ms) {
  BodyEvent e;
  e.kind = BodyKind::beat;
  e.number = number;
  e.time_ns = (found_ms - 150) * kMs;
  e.found_ns = found_ms * kMs + 500'000;  // the last sample of its millisecond
  e.error_ms = 5;
  e.next_error_ms = std::numeric_limits<float>::quiet_NaN();
  e.period_ms = 500;
  return e;
}

/// The order `tell` gives: "c6" for a change to the reason 6, "e3" for the event 3.
std::string told(const std::vector<BodyEvent>& events, const std::vector<BodyChange>& changes) {
  Teller teller(BodySensor::pulse, 7, false);
  std::string out;
  std::uint32_t sequence = 0;
  teller.tell(events, changes, {}, [&](const Message& m) {
    EXPECT_EQ(m.sequence, sequence++);
    out += (m.kind == Kind::change ? "c" + std::to_string(static_cast<int>(m.why)) : "e" + std::to_string(m.number)) + " ";
  });
  return out;
}

}  // namespace

TEST(BodyMessage, PythonAndCppReadEachOthersBytes) {
  const Bytes all = golden("messages.bin");
  const auto messages = golden_messages();
  ASSERT_EQ(messages.size() * kBytes, all.size());
  ASSERT_GT(messages.size(), 15U);
  for (std::size_t i = 0; i < messages.size(); ++i) {
    std::array<std::byte, kBytes> again{};
    ASSERT_TRUE(encode(messages[i], again));
    EXPECT_EQ(std::memcmp(again.data(), all.data() + i * kBytes, kBytes), 0) << i;
  }
  const Message& m = messages[8];  // field by field, one that has them all
  EXPECT_EQ(m.kind, Kind::beat);
  EXPECT_EQ(m.sensor, BodySensor::pulse);
  EXPECT_EQ(m.run, 0xC0FFEE01u);
  EXPECT_EQ(m.sequence, 5U);
  EXPECT_EQ(m.number, 1U);
  EXPECT_EQ(m.time_ns, 987'654'321'000'123 + 8350 * kMs + 1);
  EXPECT_EQ(m.found_ns, m.time_ns + 152 * kMs);
  EXPECT_EQ(m.next_ns, m.time_ns + 501'250'000);
  EXPECT_EQ(m.lab_ns, 1'798'300'800'000'000'123 + 8350 * kMs + 1);
  EXPECT_EQ(m.lab_error_ns, 400'000U);
  EXPECT_EQ(m.error_ms, 5.125f);
  EXPECT_EQ(m.next_error_ms, 7.25f);
  EXPECT_EQ(m.period_ms, 501.25f);
  EXPECT_EQ(m.why, BodyWhy::none);
  EXPECT_EQ(m.flags, kRigClock | kByArrival);
}

TEST(BodyMessage, AChangedByteIsRefused) {
  const Bytes all = golden("messages.bin");
  Bytes one(all.begin(), all.begin() + kBytes);
  ASSERT_TRUE(decode(one));
  for (std::size_t i = 0; i < kBytes; ++i) {
    Bytes bad = one;
    bad[i] ^= std::byte{0x10};
    EXPECT_FALSE(decode(bad)) << i;
  }
  EXPECT_FALSE(decode(std::span(one).first(kBytes - 1)));
  one.push_back(std::byte{0});
  EXPECT_FALSE(decode(one));
  EXPECT_FALSE(decode({}));
}

TEST(BodyMessage, WhatAReaderWouldRefuseIsNotEncoded) {
  std::array<std::byte, kBytes> out{};
  Message m = golden_messages()[8];
  ASSERT_TRUE(encode(m, out));
  m.period_ms = 0;
  EXPECT_FALSE(encode(m, out));
  m = golden_messages()[8];
  m.next_ns = m.found_ns;
  EXPECT_FALSE(encode(m, out));
}

TEST(BodyMessage, TheOrderIsTheOneAReaderNeeds) {
  using W = BodyWhy;
  // Measured from the millisecond of the first event on: the change first. (A change has its millisecond's first sample.)
  EXPECT_EQ(told({beat(0, 100)}, {{W::none, 100 * kMs}}), "c0 e0 ");
  // The same millisecond ends it: after the event, also when nothing had been measured before.
  EXPECT_EQ(told({beat(0, 100)}, {{W::unsteady, 100 * kMs}}), "e0 c6 ");
  EXPECT_EQ(told({beat(0, 100), beat(1, 100)}, {{W::none, 100 * kMs}, {W::unsteady, 100 * kMs}}), "c0 e0 e1 c6 ");
  // Several of each in one long block.
  EXPECT_EQ(told({beat(0, 100), beat(1, 600), beat(2, 9000)},
                 {{W::card, 700 * kMs}, {W::starting, 800 * kMs}, {W::none, 9000 * kMs}, {W::flat, 9900 * kMs}}),
            "e0 e1 c1 c7 c0 e2 c4 ");
  EXPECT_EQ(told({}, {{W::card, 5}, {W::starting, 6}}), "c1 c7 ");
  EXPECT_EQ(told({beat(3, 1), beat(4, 2)}, {}), "e3 e4 ");
}

TEST(BodyMessage, AnEventIsToldWithAllItSays) {
  BodyEvent e = beat(4, 900);
  e.kind = BodyKind::breath_out;
  e.next_ns = e.found_ns + 9;
  e.next_error_ms = 6.5f;
  e.one_missed = true;
  Teller teller(BodySensor::breath, 7, true);
  std::vector<Message> told;
  teller.tell({&e, 1}, {}, {}, [&](const Message& m) { told.push_back(m); });
  ASSERT_EQ(told.size(), 1U);
  const Message& m = told[0];
  EXPECT_EQ(m.kind, Kind::breath_out);
  EXPECT_EQ(m.sensor, BodySensor::breath);
  EXPECT_EQ(m.run, 7U);
  EXPECT_EQ(m.number, 4U);
  EXPECT_EQ(m.time_ns, e.time_ns);
  EXPECT_EQ(m.found_ns, e.found_ns);
  EXPECT_EQ(m.next_ns, *e.next_ns);
  EXPECT_EQ(m.error_ms, 5.0f);
  EXPECT_EQ(m.next_error_ms, 6.5f);
  EXPECT_EQ(m.period_ms, 500.0f);
  EXPECT_EQ(m.why, BodyWhy::none);
  EXPECT_EQ(m.flags, kByArrival | kOneMissed);
  std::array<std::byte, kBytes> out{};
  EXPECT_TRUE(encode(m, out));
}

TEST(BodyMessage, LabTimeIsSaidOnlyWhenItIsKnown) {
  Teller teller(BodySensor::pulse, 7, true);
  const Message unknown = teller.state(BodyWhy::card, 5'000, {});
  EXPECT_EQ(unknown.lab_ns, 0);
  EXPECT_EQ(unknown.lab_error_ns, kUnknownError);
  EXPECT_EQ(unknown.flags, kByArrival);
  const Message known = teller.state(BodyWhy::card, 5'000, {7'000, 1'000'000, 40, true});
  EXPECT_EQ(known.lab_ns, 998'000);
  EXPECT_EQ(known.lab_error_ns, 40U);
  EXPECT_EQ(known.flags, kByArrival | kRigClock);
  // An error without a time, a time that would lie before 1970, and one past the last number: none is a lab time.
  constexpr std::int64_t kMost = std::numeric_limits<std::int64_t>::max();
  for (const LabTime& lab : {LabTime{7'000, 0, 40, true}, LabTime{7'000, 2'000, 40, true}, LabTime{0, kMost, 40, true},
                             LabTime{-kMost, 5, 40, true}}) {
    const Message m = teller.state(BodyWhy::card, 5'000, lab);
    EXPECT_EQ(m.lab_ns, 0);
    EXPECT_EQ(m.lab_error_ns, kUnknownError);
    std::array<std::byte, kBytes> out{};
    EXPECT_TRUE(encode(m, out));
  }
}

TEST(BodyMessage, TellingAndEncodingAllocateNothing) {
  const std::vector<BodyEvent> events{beat(0, 100), beat(1, 600)};
  const std::vector<BodyChange> changes{{BodyWhy::none, 100 * kMs}, {BodyWhy::flat, 700 * kMs}};
  std::array<std::byte, kBytes> out{};
  std::size_t good = 0;
  {
    CountAllocations counted;
    Teller teller(BodySensor::pulse, 7, false);
    good += encode(teller.state(BodyWhy::card, 1, {}), out) ? 1 : 0;
    teller.tell(events, changes, {1, 2'000'000'000, 3, true}, [&](const Message& m) { good += encode(m, out) ? 1 : 0; });
    EXPECT_EQ(counted.count(), 0U);
  }
  EXPECT_EQ(good, 5U);
}

TEST(BodyFile, IsPythonsToTheByte) {
  const Folder folder;
  const std::string path = folder.path / "body.bin";
  {
    File file(path, golden_sensors());
    const auto messages = golden_messages();
    EXPECT_TRUE(file.write(std::span(messages).first(3)));
    const Bytes so_far = bytes_of(path), whole = golden("body.bin");  // before it is closed: a program that dies leaves this
    ASSERT_EQ(so_far.size(), whole.size() - (messages.size() - 3) * kBytes);
    EXPECT_TRUE(file.write(std::span(messages).subspan(3)));
    EXPECT_TRUE(file.write({}));
    EXPECT_TRUE(file.close());
    EXPECT_TRUE(file.close());
    EXPECT_EQ(file.error(), "");
    EXPECT_FALSE(file.write(messages));  // closed
  }
  EXPECT_EQ(bytes_of(path), golden("body.bin"));
}

TEST(BodyFile, NeverGoesOverAFileThatIsThere) {
  const Folder folder;
  const std::string path = folder.path / "body.bin";
  std::ofstream(path) << "a finding";
  EXPECT_NE(refused(path, golden_sensors()).find("cannot be made"), std::string::npos);
  EXPECT_EQ(bytes_of(path).size(), 9U);
  EXPECT_NE(refused(folder.path / "none" / "body.bin", golden_sensors()), "");
}

TEST(BodyFile, RefusesAHeaderThatBreaksARule) {
  const Folder folder;
  const std::string path = folder.path / "body.bin";
  const auto good = golden_sensors();
  std::vector<std::vector<SensorEntry>> wrong{{}, {good[1], good[0]}, {good[0], good[0]}, {good[0], good[1], good[1]}};
  for (const std::string& name : {std::string(), std::string("a/b.toml"), std::string("a\\b"), std::string("a\nb"),
                                  std::string("a\xFF"), std::string(256, 'a')}) {
    wrong.push_back({good[0]});
    wrong.back()[0].file = name;
  }
  for (const std::string& sha : {std::string(), std::string(64, 'A'), std::string(63, 'a')}) {
    wrong.push_back({good[0]});
    wrong.back()[0].sha256 = sha;
  }
  wrong.push_back({good[0]});
  wrong.back()[0].settings = {};  // nobody set them
  for (const double bad : {0.0, -1.0, 2001.0, std::nan(""), std::numeric_limits<double>::infinity()}) {
    wrong.push_back({good[0]});
    wrong.back()[0].settings.wait_ms = bad;
  }
  for (const auto& sensors : wrong) EXPECT_NE(refused(path, sensors).find("break a rule"), std::string::npos);
  EXPECT_FALSE(fs::exists(path));
}

TEST(BodyFile, AMessageOutOfPlaceStopsItAndIsTold) {
  const auto messages = golden_messages();
  const auto sensors = golden_sensors();
  Message other_run = messages[2], broken = messages[2];
  other_run.run += 1;
  broken.flags = 0x80;
  const std::vector<std::pair<std::string, Message>> wrong{{"first message", messages[8]},  // no state before it
                                                           {"does not name", messages[1]},
                                                           {"another run", other_run},
                                                           {"out of its order", messages[0]},
                                                           {"breaks a rule", broken}};
  for (const auto& [why, message] : wrong) {
    const Folder folder;
    const std::string path = folder.path / "body.bin";
    File file(path, std::span(sensors).first(1));
    if (why != "first message") {
      ASSERT_TRUE(file.write(std::span(messages).first(1)));
    }
    const auto before = fs::file_size(path);
    EXPECT_FALSE(file.write({&message, 1})) << why;
    EXPECT_NE(file.error().find(why), std::string::npos) << file.error();
    EXPECT_FALSE(file.write(std::span(messages).subspan(2, 1)));  // a good one, but the file has stopped
    EXPECT_FALSE(file.close());
    EXPECT_EQ(fs::file_size(path), before);
  }
}

TEST(BodyFile, AFullDiskIsToldAndEveryWholeMessageStays) {
  const Folder folder;
  const std::string path = folder.path / "body.bin";
  const auto messages = golden_messages();
  const Bytes whole = golden("body.bin");
  const std::size_t room = whole.size() - (messages.size() - 4) * kBytes + 30;  // four messages, and a piece of the fifth
  std::signal(SIGXFSZ, SIG_IGN);  // so that too large a file is an error of the write, as a full disk is
  rlimit was{};
  ASSERT_EQ(::getrlimit(RLIMIT_FSIZE, &was), 0);
  rlimit less = was;
  less.rlim_cur = room;
  File file(path, golden_sensors());
  ASSERT_EQ(::setrlimit(RLIMIT_FSIZE, &less), 0);
  const bool first = file.write(std::span(messages).first(2)), second = file.write(std::span(messages).subspan(2));
  ASSERT_EQ(::setrlimit(RLIMIT_FSIZE, &was), 0);
  EXPECT_TRUE(first);
  EXPECT_FALSE(second);
  EXPECT_NE(file.error().find("cannot be written"), std::string::npos) << file.error();
  EXPECT_FALSE(file.write(std::span(messages).last(1)));  // there is room again, but a hole would not be seen
  EXPECT_FALSE(file.close());
  EXPECT_EQ(bytes_of(path), Bytes(whole.begin(), whole.begin() + static_cast<std::ptrdiff_t>(room)));
}

TEST(BodyFile, NamesTheSensorsFileThatWasUsed) {
  const std::string path = std::string(XSPECTATOR_TESTS) + "/../sensors/example-pulse.toml";
  SensorFacts used = load_sensor(path);
  const BodySettings settings{90, 300, 0.2, 1, 60, 950, 100, 30, 4};
  const SensorEntry entry = sensor_entry(BodySensor::pulse, path, used, settings);
  EXPECT_EQ(entry.settings, settings);
  EXPECT_EQ(entry.file, "example-pulse.toml");
  const Bytes bytes = bytes_of(path);
  EXPECT_EQ(entry.sha256, sha256_hex({reinterpret_cast<const char*>(bytes.data()), bytes.size()}));
  used.delay_ms += 1;  // the file was changed since
  EXPECT_THROW(sensor_entry(BodySensor::pulse, path, used, settings), FileError);
  EXPECT_THROW(sensor_entry(BodySensor::pulse, "no such file", used, settings), FileError);
}
