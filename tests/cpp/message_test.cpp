// The signals message in C++ (docs/contracts/signals-message.md), held to the golden files Python writes
// (tests/golden/message-v2/, tools/make_golden.py): C++ reads Python's bytes, and what it packs again is the same.

#include "xspectator/message.hpp"

#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <map>
#include <memory>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

#include "allocations.hpp"
#include "xspectator/crc32.hpp"

namespace fs = std::filesystem;
using namespace xspectator::message;

namespace {

using Bytes = std::vector<std::byte>;
const fs::path kGolden = fs::path(XSPECTATOR_TESTS) / "golden" / "message-v2";
constexpr std::array<std::uint8_t, 10> kWhys{0, 1, 2, 3, 4, 5, 6, 7, 10, 11};  // 8 and 9 are the page message's
constexpr float kNan = std::numeric_limits<float>::quiet_NaN();

Bytes read(const fs::path& path) {
  std::ifstream in(path, std::ios::binary);
  std::vector<char> chars((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  Bytes out(chars.size());
  std::memcpy(out.data(), chars.data(), chars.size());
  return out;
}

Bytes golden(const std::string& name) { return read(kGolden / (name + ".bin")); }

std::map<std::string, Bytes> all_golden() {
  std::map<std::string, Bytes> out;
  for (const auto& entry : fs::directory_iterator(kGolden))
    if (entry.path().extension() == ".bin") out[entry.path().stem().string()] = read(entry.path());
  return out;
}

std::map<std::uint32_t, Table> golden_tables() {
  std::map<std::uint32_t, Table> out;
  for (const auto& [name, bytes] : all_golden()) {
    const auto header = unpack_header(bytes);
    if (header && header->kind == Kind::table) {
      auto table = unpack_table(bytes);
      if (table) out.emplace(header->table_id, std::move(*table));
    }
  }
  return out;
}

Table example() { return unpack_table(golden("table_example")).value(); }

/// Two records read from a pulses message, with the storage they live in.
struct Read {
  explicit Read(const Layout& layout) : newer(layout), older(layout) {}
  RecordStorage newer, older;
  std::array<RecordView, 2> views() const { return {newer.view(), older.view()}; }
};

std::unique_ptr<Read> read_two(const Layout& layout, const Bytes& message) {
  auto out = std::make_unique<Read>(layout);
  EXPECT_TRUE(unpack_record(layout, message, 0, out->newer.view()));
  EXPECT_TRUE(unpack_record(layout, message, 1, out->older.view()));
  return out;
}

std::size_t repack(const Layout& layout, const Header& header, std::span<const RecordView> views, Bytes& out) {
  out.assign(kMaxBytes, std::byte{0});
  const std::size_t n = pack_pulses(layout, header, views, out);
  out.resize(n);
  return n;
}

}  // namespace

TEST(Crc32, IsZlibs) {
  EXPECT_EQ(xspectator::crc32(std::string_view("123456789")), 0xCBF43926u);  // the standard check value
  EXPECT_EQ(xspectator::crc32(std::string_view("")), 0u);
  // Carried on, as zlib's crc32(crc, ...): in two pieces is the same as in one.
  EXPECT_EQ(xspectator::crc32(std::string_view("6789"), xspectator::crc32(std::string_view("12345"))), 0xCBF43926u);
  // Python's zlib.crc32 of each golden table's JSON is its id (or 1 for a CRC of 0): read the other way below.
  for (const auto& [name, bytes] : all_golden()) {
    const auto header = unpack_header(bytes);
    ASSERT_TRUE(header) << name;
    if (header->kind != Kind::table) continue;
    const auto crc = xspectator::crc32(std::span(bytes).subspan(kHeaderBytes));
    EXPECT_EQ(crc == 0 ? 1u : crc, header->table_id) << name;
  }
}

TEST(MessageGolden, PythonAndCppReadEachOthersBytes) {
  const auto files = all_golden();
  for (const char* name : {"table_example", "table_escapes", "table_crc_zero", "largest_table", "one_set", "two_sets",
                           "camera_lost", "each_why", "clock_unknown", "skipped_saturated", "no_head", "largest"})
    ASSERT_TRUE(files.contains(name)) << name;
  std::map<std::uint32_t, Table> tables;
  for (const auto& [name, bytes] : files) {
    const auto header = unpack_header(bytes);
    ASSERT_TRUE(header) << name;
    if (header->kind != Kind::table) continue;
    const auto table = unpack_table(bytes);
    ASSERT_TRUE(table) << name;
    EXPECT_EQ(table_id(*table), header->table_id) << name;
    EXPECT_EQ(pack_table(*header, *table), bytes) << name;
    tables.emplace(header->table_id, *table);
  }
  ASSERT_EQ(tables.size(), 4u);
  int pulses = 0;
  for (const auto& [name, bytes] : files) {
    const auto header = unpack_header(bytes);
    if (header->kind != Kind::pulses) continue;
    ++pulses;
    ASSERT_TRUE(tables.contains(header->table_id)) << name;
    const Layout layout(tables.at(header->table_id));
    EXPECT_EQ(header->bytes, header->records * layout.record_bytes()) << name;
    Read r(layout);
    ASSERT_TRUE(unpack_record(layout, bytes, 0, r.newer.view())) << name;
    if (header->records == 2) {  // gtest's assertions are an if-else inside: braces, or g++ warns
      ASSERT_TRUE(unpack_record(layout, bytes, 1, r.older.view())) << name;
    }
    const auto views = r.views();
    Bytes out;
    ASSERT_EQ(repack(layout, *header, std::span(views).first(header->records), out), bytes.size()) << name;
    EXPECT_EQ(out, bytes) << name;
  }
  EXPECT_EQ(pulses, 8);
  EXPECT_EQ(files.at("largest").size(), 7720u);
  EXPECT_LE(files.at("largest_table").size(), kMaxBytes);
  // What C++ read, in the escaped table: the four-byte character came back whole.
  EXPECT_EQ(unpack_table(files.at("table_escapes")).value().cameras[0].keypoints[3], "smile \xF0\x9F\x98\x80");
}

TEST(MessageGolden, CppReadsEachFieldAsPythonWroteIt) {
  // The values tools/make_golden.py put in, read at the contract's offsets. The round trip above cannot see two fields
  // of one type swapped alike in reading and writing; this can.
  constexpr std::int64_t kSent = 1'766'102'400'000'000'000;
  const Layout layout(example());
  RecordStorage r(layout);
  const Bytes two = golden("two_sets");
  const Header h = unpack_header(two).value();
  EXPECT_EQ(h.kind, Kind::pulses);
  EXPECT_EQ(h.records, 2);
  EXPECT_EQ(h.run, 0x5EED0001u);
  EXPECT_EQ(h.table_id, layout.table_id());
  EXPECT_EQ(h.sent_ns, kSent);
  EXPECT_EQ(h.rate_hz, 100);
  EXPECT_EQ(h.flags, kRigClock);
  EXPECT_EQ(h.bytes, 2 * layout.record_bytes());
  ASSERT_TRUE(unpack_record(layout, two, 0, r.view()));
  const RecordView& v = r.view();
  EXPECT_EQ(v.set, 101u);
  EXPECT_EQ(v.mid_rig_ns, kSent - 9'000'000 + 10'000'000);
  EXPECT_EQ(v.rig_error_ns, 250'000u);
  EXPECT_EQ(v.mid_lab_ns, kSent - 8'000'000 + 10'000'000);
  EXPECT_EQ(v.lab_error_ns, 400'000u);
  EXPECT_EQ(v.skipped, 0);
  EXPECT_EQ(v.flags, 0);
  EXPECT_EQ(v.present, 0x1F);
  EXPECT_EQ(v.status, (std::array<std::uint8_t, kSlots>{0, 0, 0, 0, 0}));
  // Keypoint j of slot k: 100 + 16.25 j + shift, 50 + 8.5 k + shift, (j mod 9) / 8; shift 0.5 (set mod 7) = 1.5.
  EXPECT_EQ(v.keypoints[3][11].x, 100.0f + 16.25f * 11 + 1.5f);
  EXPECT_EQ(v.keypoints[3][11].y, 50.0f + 8.5f * 3 + 1.5f);
  EXPECT_EQ(v.keypoints[3][11].likelihood, 2.0f / 8);
  EXPECT_EQ(v.signals[3].state, 1);  // on for i mod 3 == 0
  EXPECT_EQ(v.signals[4].state, 0);
  EXPECT_EQ(v.signals[4].changes, 2 * 4 + 101 % 5);
  EXPECT_EQ(v.sound[5], -30.0f + 2.5f * 5 + 1.5f);
  EXPECT_EQ(v.head.state, 0);
  EXPECT_EQ(v.head.why, 0);
  EXPECT_EQ(v.head.flags, 0);
  EXPECT_EQ(v.head.cameras, 0b10011);
  EXPECT_EQ(v.head.used, 21);
  EXPECT_EQ(v.head.left_out, 1);
  EXPECT_EQ(v.head.mm, (std::array<float, 3>{12.5f + 1.5f, -20.25f, 305.0f}));
  EXPECT_EQ(v.head.mm_error, (std::array<float, 3>{1.5f, 1.25f, 3.5f}));
  EXPECT_EQ(v.head.mm_fit, (std::array<float, 3>{1.0f, 0.75f, 2.5f}));
  EXPECT_EQ(v.head.mm_noise, (std::array<float, 3>{0.5f, 0.25f, 0.75f}));
  EXPECT_EQ(v.head.deg, (std::array<float, 3>{-15.5f + 1.5f, 4.75f, 2.25f}));
  EXPECT_EQ(v.head.deg_error, (std::array<float, 3>{2.0f, 1.75f, 1.0f}));
  EXPECT_EQ(v.head.deg_fit, (std::array<float, 3>{1.5f, 1.625f, 0.75f}));
  EXPECT_EQ(v.head.deg_noise, (std::array<float, 3>{1.25f, 1.5f, 0.375f}));
  ASSERT_TRUE(unpack_record(layout, two, 1, r.view()));
  EXPECT_EQ(r.view().set, 100u);

  const Bytes unknown = golden("clock_unknown");
  EXPECT_EQ(unpack_header(unknown).value().flags, 0);
  ASSERT_TRUE(unpack_record(layout, unknown, 0, r.view()));
  EXPECT_EQ(r.view().rig_error_ns, kUnknownError);
  EXPECT_EQ(r.view().lab_error_ns, kUnknownError);
  EXPECT_EQ(r.view().mid_lab_ns, 0);
  EXPECT_EQ(r.view().flags, kArrivalTime | kSoundByArrival);

  ASSERT_TRUE(unpack_record(layout, golden("skipped_saturated"), 0, r.view()));
  EXPECT_EQ(r.view().skipped, kSkippedMax);
  EXPECT_EQ(r.view().set, 200'000u);

  ASSERT_TRUE(unpack_record(layout, golden("each_why"), 0, r.view()));
  ASSERT_EQ(r.view().signals.size(), kWhys.size());
  for (std::size_t i = 0; i < kWhys.size(); ++i) {
    EXPECT_EQ(r.view().signals[i].why, kWhys[i]);
    EXPECT_EQ(r.view().signals[i].state, i == 0 ? 1 : 2);
  }
  EXPECT_EQ(r.view().status, (std::array<std::uint8_t, kSlots>{0, 1, 3, 4, 6}));
  EXPECT_EQ(r.view().present, 0b01101);
  EXPECT_EQ(r.view().head.state, 2);
  EXPECT_EQ(r.view().head.why, static_cast<std::uint8_t>(Why::likelihood));
  EXPECT_EQ(r.view().head.flags, kHeadProvisional);
  EXPECT_TRUE(std::isnan(r.view().head.mm[0]) && std::isnan(r.view().head.deg_error[2]));
  EXPECT_TRUE(std::isnan(r.view().sound[0]));
  EXPECT_TRUE(std::isnan(r.view().keypoints[1][0].x));
  ASSERT_TRUE(unpack_record(layout, golden("each_why"), 1, r.view()));
  EXPECT_EQ(r.view().status, (std::array<std::uint8_t, kSlots>{0, 5, 0, 0, 0}));
  EXPECT_EQ(r.view().present, 0b11101);

  ASSERT_TRUE(unpack_record(layout, golden("camera_lost"), 0, r.view()));
  EXPECT_EQ(r.view().status[2], static_cast<std::uint8_t>(Status::camera_lost));
  EXPECT_EQ(r.view().present, 0b11011);
  EXPECT_EQ(r.view().signals[0].why, static_cast<std::uint8_t>(Why::camera));
}

TEST(MessageGolden, ATableWhoseCrcIsZeroHasIdOne) {
  const Bytes bytes = golden("table_crc_zero");
  EXPECT_EQ(xspectator::crc32(std::span(bytes).subspan(kHeaderBytes)), 0u);
  EXPECT_EQ(unpack_header(bytes).value().table_id, 1u);
  EXPECT_EQ(table_id(unpack_table(bytes).value()), 1u);
  EXPECT_EQ(Layout(unpack_table(bytes).value()).table_id(), 1u);
  Bytes zero = bytes;
  // By at(): g++ 16 takes the vector for possibly empty and refuses a std::fill here (-Warray-bounds).
  for (std::size_t i = 12; i < 16; ++i) zero.at(i) = std::byte{0};
  EXPECT_FALSE(unpack_header(zero));
  EXPECT_FALSE(unpack_table(zero));
}

TEST(MessageRefusals, DamagedMessagesAreRefusedNeverMisread) {
  const Table table = example();
  const Layout layout(table);
  const Bytes two = golden("two_sets");
  RecordStorage storage(layout);
  ASSERT_TRUE(unpack_record(layout, two, 1, storage.view()));

  for (std::size_t length = 0; length < two.size(); ++length) {
    const Bytes cut(two.begin(), two.begin() + static_cast<std::ptrdiff_t>(length));
    EXPECT_FALSE(unpack_header(cut)) << length;
    EXPECT_FALSE(unpack_record(layout, cut, 0, storage.view())) << length;
  }
  auto patched = [&](std::size_t at, std::initializer_list<std::uint8_t> values) {
    Bytes out = two;
    for (const auto v : values) out[at++] = std::byte{v};
    return out;
  };
  const std::size_t size = layout.record_bytes();
  Bytes swapped(two.begin(), two.begin() + 32);
  swapped.insert(swapped.end(), two.begin() + 32 + static_cast<std::ptrdiff_t>(size), two.end());
  swapped.insert(swapped.end(), two.begin() + 32, two.begin() + 32 + static_cast<std::ptrdiff_t>(size));
  Bytes longer = two;
  longer.push_back(std::byte{0});
  const std::uint32_t bytes = static_cast<std::uint32_t>(two.size() - kHeaderBytes);
  const std::map<std::string, Bytes> damaged = {
      {"magic", patched(3, {'H'})},
      {"version 1", patched(4, {1, 0})},
      {"version 3", patched(4, {3, 0})},
      {"kind 3", patched(6, {3})},
      {"0 records", patched(7, {0})},
      {"3 records", patched(7, {3})},
      {"1 record, 2 records' bytes", patched(7, {1})},
      {"a byte count too large", patched(28, {static_cast<std::uint8_t>(bytes + 1), static_cast<std::uint8_t>((bytes + 1) >> 8)})},
      {"a byte count too small", patched(28, {static_cast<std::uint8_t>(bytes - 1), static_cast<std::uint8_t>((bytes - 1) >> 8)})},
      {"a byte more than counted", longer},
      {"header flag bit 1", patched(26, {3})},
      {"a table id 0", patched(12, {0, 0, 0, 0})},
      {"another table's id", patched(12, {1, 2, 3, 4})},
      {"records oldest first", swapped},
  };
  for (const auto& [what, bad] : damaged) {
    EXPECT_FALSE(unpack_record(layout, bad, 0, storage.view())) << what;
    EXPECT_FALSE(unpack_record(layout, bad, 1, storage.view())) << what;
  }
  EXPECT_FALSE(unpack_record(layout, two, 2, storage.view()));  // no record 2

  const Bytes table_bytes = golden("table_example");
  for (Bytes bad : {Bytes(table_bytes.begin(), table_bytes.end() - 1), table_bytes, table_bytes}) {
    if (bad.size() == table_bytes.size()) bad[40] = std::byte{'X'};  // the CRC no longer agrees
    EXPECT_FALSE(unpack_table(bad));
  }
  Bytes spaced = table_bytes;  // the same table with a space: not canonical, even with its CRC made right
  spaced.insert(spaced.begin() + 44, std::byte{' '});
  const std::uint32_t crc = xspectator::crc32(std::span(spaced).subspan(kHeaderBytes));
  const std::uint32_t spaced_bytes = static_cast<std::uint32_t>(spaced.size() - kHeaderBytes);
  for (int i = 0; i < 4; ++i) {
    spaced[12 + static_cast<std::size_t>(i)] = std::byte{static_cast<std::uint8_t>(crc >> (8 * i))};
    spaced[28 + static_cast<std::size_t>(i)] = std::byte{static_cast<std::uint8_t>(spaced_bytes >> (8 * i))};
  }
  ASSERT_TRUE(unpack_header(spaced));
  EXPECT_FALSE(unpack_table(spaced));

  // 10,000 random buffers: golden files with bytes changed, cut or lengthened, and noise behind a good header. Nothing
  // may crash, and whatever is read must pack again to the very same bytes.
  const auto tables = golden_tables();
  std::vector<Bytes> sources;
  for (const auto& [name, b] : all_golden()) sources.push_back(b);
  std::mt19937_64 rng(1);
  auto below = [&](std::size_t n) { return static_cast<std::size_t>(rng() % n); };
  int accepted = 0;
  for (int i = 0; i < 10'000; ++i) {
    Bytes b = sources[below(sources.size())];
    switch (below(4)) {
      case 0:
        for (std::size_t k = 1 + below(3); k > 0; --k) b[below(b.size())] = std::byte{static_cast<std::uint8_t>(rng())};
        break;
      case 1:
        b.resize(below(b.size() + 1));
        break;
      case 2:
        b.resize(32);
        for (std::size_t k = below(2000); k > 0; --k) b.push_back(std::byte{static_cast<std::uint8_t>(rng())});
        break;
      default:
        b.resize(below(9000));
        for (auto& x : b) x = std::byte{static_cast<std::uint8_t>(rng())};
    }
    const auto header = unpack_header(b);
    if (!header) continue;
    if (header->kind == Kind::table) {
      if (const auto t = unpack_table(b)) {
        ++accepted;
        EXPECT_EQ(pack_table(*header, *t), b) << i;
      }
      continue;
    }
    if (!tables.contains(header->table_id)) continue;
    const Layout l(tables.at(header->table_id));
    Read r(l);
    if (!unpack_record(l, b, 0, r.newer.view())) continue;
    if (header->records == 2) {  // the message, whole
      EXPECT_TRUE(unpack_record(l, b, 1, r.older.view())) << i;
    }
    ++accepted;
    const auto views = r.views();
    Bytes out;
    repack(l, *header, std::span(views).first(header->records), out);
    EXPECT_EQ(out, b) << i;
  }
  EXPECT_GT(accepted, 0);
  EXPECT_LT(accepted, 10'000);
}

namespace {

/// A message from `one_set` with signal 3's state and why written over, past the packer.
Bytes signal_patched(const Layout& layout, std::uint8_t state, std::uint8_t why) {
  Bytes b = golden("one_set");
  std::size_t at = kHeaderBytes + kRecordFixedBytes;
  for (std::size_t k = 0; k < kSlots; ++k) at += 12 * layout.keypoints(k);
  at += 4 * 3;
  b[at] = std::byte{state};
  b[at + 1] = std::byte{why};
  return b;
}

}  // namespace

TEST(MessageRules, NotMeasuredCarriesItsReason) {
  const Layout layout(example());
  RecordStorage r(layout);
  const Bytes one = golden("one_set");
  const Header header = unpack_header(one).value();
  ASSERT_TRUE(unpack_record(layout, one, 0, r.view()));
  Bytes out(kMaxBytes);
  const std::array<RecordView, 1> views{r.view()};
  for (const std::uint8_t why : kWhys) {  // the good ones
    r.view().signals[3] = {why == 0 ? std::uint8_t{1} : std::uint8_t{2}, why, 0};
    EXPECT_GT(pack_pulses(layout, header, views, out), 0u) << int(why);
    EXPECT_TRUE(unpack_record(layout, signal_patched(layout, r.view().signals[3].state, why), 0, r.view()));
    ASSERT_TRUE(unpack_record(layout, one, 0, r.view()));
  }
  const std::array<std::pair<std::uint8_t, std::uint8_t>, 9> bad{
      {{2, 0}, {0, 1}, {1, 7}, {1, 6}, {3, 1}, {2, 8}, {2, 9}, {2, 12}, {0, 10}}};
  for (const auto& [state, why] : bad) {
    r.view().signals[3] = {state, why, 0};
    EXPECT_EQ(pack_pulses(layout, header, views, out), 0u) << int(state) << " " << int(why);
    RecordStorage into(layout);
    EXPECT_FALSE(unpack_record(layout, signal_patched(layout, state, why), 0, into.view()))
        << int(state) << " " << int(why);
  }
}

TEST(MessageRules, ALostCameraCannotCarryAKeypoint) {
  const Layout layout(example());
  const Bytes lost = golden("camera_lost");
  const Header header = unpack_header(lost).value();
  auto two = read_two(layout, lost);
  ASSERT_EQ(two->newer.view().status[2], static_cast<std::uint8_t>(Status::camera_lost));
  Bytes out;
  auto views = two->views();
  ASSERT_EQ(repack(layout, header, views, out), lost.size());
  for (const Keypoint bad : {Keypoint{12.0f, kNan, 0.0f}, Keypoint{kNan, 3.0f, 0.0f}, Keypoint{kNan, kNan, 0.5f}}) {
    two->newer.view().keypoints[2][0] = bad;
    views = two->views();
    EXPECT_EQ(repack(layout, header, views, out), 0u);
  }
  // Written past the packer: slot 2's first x made finite.
  Bytes b = lost;
  const std::size_t at = kHeaderBytes + kRecordFixedBytes + 12 * (layout.keypoints(0) + layout.keypoints(1));
  const float twelve = 12.0f;
  std::memcpy(b.data() + at, &twelve, 4);
  RecordStorage into(layout);
  EXPECT_FALSE(unpack_record(layout, b, 0, into.view()));
  EXPECT_FALSE(unpack_record(layout, b, 1, into.view()));
  // A measured slot needs its frame; a lost one may not have one.
  two = read_two(layout, lost);
  two->newer.view().present |= 0b0100;
  views = two->views();
  EXPECT_EQ(repack(layout, header, views, out), 0u);
  two = read_two(layout, lost);
  two->newer.view().present &= static_cast<std::uint8_t>(~0b0001);
  views = two->views();
  EXPECT_EQ(repack(layout, header, views, out), 0u);
}

TEST(MessageRules, ASlotNotDueOrBlockedHasNoPictureAndNoKeypoint) {
  const Layout layout(example());
  const Bytes one = golden("one_set");
  const Header header = unpack_header(one).value();
  for (const Status status : {Status::not_due, Status::blocked}) {
    RecordStorage r(layout);
    ASSERT_TRUE(unpack_record(layout, one, 0, r.view()));
    RecordView& v = r.view();
    v.status[2] = static_cast<std::uint8_t>(status);
    v.present = 0b11011;
    Bytes out;
    EXPECT_EQ(repack(layout, header, std::span(&v, 1), out), 0u);  // it carries keypoints still
    for (auto& k : v.keypoints[2]) k = {kNan, kNan, 0.0f};
    ASSERT_EQ(repack(layout, header, std::span(&v, 1), out), one.size());
    RecordStorage back(layout);
    ASSERT_TRUE(unpack_record(layout, out, 0, back.view()));
    EXPECT_EQ(back.view().status[2], static_cast<std::uint8_t>(status));
    v.keypoints[2][11].likelihood = 0.5f;
    EXPECT_EQ(repack(layout, header, std::span(&v, 1), out), 0u);
    v.keypoints[2][11].likelihood = 0.0f;
    v.present = 0b11111;
    EXPECT_EQ(repack(layout, header, std::span(&v, 1), out), 0u);
    v.present = 0b11011;
    v.status[2] = 7;
    EXPECT_EQ(repack(layout, header, std::span(&v, 1), out), 0u);
  }
}

namespace {

/// Whether a record of `one_set`'s with `head` in it is packed under `layout`.
bool packs(const Layout& layout, const Head& head, std::uint8_t last_status = 0) {
  const Bytes one = golden("one_set");
  Header header = unpack_header(one).value();
  header.table_id = layout.table_id();
  RecordStorage r(layout);
  EXPECT_TRUE(unpack_record(Layout(example()), one, 0, r.view()));
  RecordView& v = r.view();
  v.head = head;
  if (last_status != 0) {
    v.status[4] = last_status;
    v.present = 0b01111;
    for (auto& k : v.keypoints[4]) k = {kNan, kNan, 0.0f};
  }
  Bytes out;
  return repack(layout, header, std::span(&v, 1), out) > 0;
}

Head a_head() {
  return {0, 0, 0, 0b10011, 21, 1, {12, -20, 305}, {1.5f, 1, 3}, {1, 0.75f, 2}, {0.5f, 0.5f, 1},
          {-15, 4, 2}, {2, 1, 1}, {1.5f, 0.75f, 0.75f}, {1, 0.5f, 0.5f}};
}

constexpr std::array kNumbers{&Head::mm,  &Head::mm_error,  &Head::mm_fit,  &Head::mm_noise,
                              &Head::deg, &Head::deg_error, &Head::deg_fit, &Head::deg_noise};

}  // namespace

TEST(MessageHead, AHeadAsMadeSaysNotMeasuredForNoCalibration) {
  const Head h;
  EXPECT_EQ(h.state, static_cast<std::uint8_t>(State::not_measured));
  EXPECT_EQ(h.why, static_cast<std::uint8_t>(Why::not_calibrated));
  for (const auto& part : {h.mm, h.mm_error, h.mm_fit, h.mm_noise, h.deg, h.deg_error, h.deg_fit, h.deg_noise})
    for (const float v : part) EXPECT_TRUE(std::isnan(v));
  EXPECT_EQ(h.flags + h.cameras + h.used + h.left_out, 0);
  EXPECT_TRUE(packs(Layout(example()), h));
}

TEST(MessageHead, AMeasuredHeadIsANumberWithItsError) {
  const Layout layout(example());
  ASSERT_TRUE(packs(layout, a_head()));
  for (const auto part : kNumbers)
    for (std::size_t i = 0; i < 3; ++i) {
      for (const float bad : {kNan, std::numeric_limits<float>::infinity()}) {
        Head h = a_head();
        (h.*part)[i] = bad;
        EXPECT_FALSE(packs(layout, h)) << i;
      }
      const bool error = part != &Head::mm && part != &Head::deg;
      for (const float value : {0.0f, -1.0f}) {
        Head h = a_head();
        (h.*part)[i] = value;
        EXPECT_EQ(packs(layout, h), !error) << i;
      }
    }
  for (const auto& [total, noise] : {std::pair{&Head::mm_error, &Head::mm_fit}, std::pair{&Head::mm_fit, &Head::mm_noise},
                                     std::pair{&Head::deg_error, &Head::deg_fit}, std::pair{&Head::deg_fit, &Head::deg_noise}})
    for (std::size_t i = 0; i < 3; ++i) {  // noise <= fit <= total: each is part of the one before, and may be all of it
      Head h = a_head();
      (h.*noise)[i] = (h.*total)[i];
      EXPECT_TRUE(packs(layout, h)) << i;
      (h.*noise)[i] = std::nextafter((h.*total)[i], 100.0f);
      EXPECT_FALSE(packs(layout, h)) << i;
    }
  for (const auto count : {&Head::cameras, &Head::used}) {  // measured by no camera, or from no point
    Head h = a_head();
    h.*count = 0;
    EXPECT_FALSE(packs(layout, h));
  }
  Head h = a_head();
  h.flags = kHeadProvisional;
  EXPECT_TRUE(packs(layout, h));
  h.flags = 2;
  EXPECT_FALSE(packs(layout, h));
}

TEST(MessageHead, AHeadNamesOnlyCamerasThatWereMeasured) {
  const Layout layout(example());
  Head without = a_head(), beyond = a_head();
  without.cameras = 0b00011;
  beyond.cameras = 0b100000;
  EXPECT_FALSE(packs(layout, beyond));
  for (const std::uint8_t status : {1, 2, 3, 4, 5, 6}) {
    EXPECT_FALSE(packs(layout, a_head(), status)) << int(status);
    EXPECT_TRUE(packs(layout, without, status)) << int(status);
  }
}

TEST(MessageHead, AHeadNotMeasuredSaysWhyAndCarriesNoNumber) {
  const Layout layout(example());
  const std::array<std::pair<std::uint8_t, std::uint8_t>, 8> bad{
      {{0, 7}, {2, 0}, {1, 0}, {1, 7}, {3, 7}, {2, 8}, {2, 9}, {2, 12}}};
  for (Head h : {Head{}, a_head()})
    for (const auto& [state, why] : bad) {
      h.state = state, h.why = why;
      EXPECT_FALSE(packs(layout, h)) << int(state) << " " << int(why);
    }
  for (const std::uint8_t why : kWhys) {
    Head h;
    h.why = why;
    EXPECT_EQ(packs(layout, h), why != 0) << int(why);
  }
  for (const auto part : kNumbers)
    for (std::size_t i = 0; i < 3; ++i) {
      Head h;
      (h.*part)[i] = 0.0f;
      EXPECT_FALSE(packs(layout, h)) << i;
    }
  for (const auto count : {&Head::cameras, &Head::used, &Head::left_out}) {
    Head h;
    h.*count = 1;
    EXPECT_FALSE(packs(layout, h));
  }
}

TEST(MessageHead, ATableWithoutAShapeOrACalibrationHasNoHead) {
  for (const HeadEntry& entry : {HeadEntry{}, HeadEntry{"fixture-head@1", ""}, HeadEntry{"", "0011223344556677"}}) {
    Table table = example();
    table.head = entry;
    const Layout layout(table);
    EXPECT_FALSE(packs(layout, a_head()));
    for (const std::uint8_t why : kWhys) {
      Head h;
      h.why = why;
      EXPECT_EQ(packs(layout, h), why == 5 || why == 6) << int(why);
    }
  }
}

TEST(MessageHead, AZeroByteThatIsNotZeroIsRefused) {
  const Layout layout(example());
  const Bytes one = golden("one_set");
  RecordStorage r(layout);
  ASSERT_TRUE(unpack_record(layout, one, 0, r.view()));
  for (const std::size_t at : {41, 42, 43, 50, 51}) {
    Bytes b = one;
    b[kHeaderBytes + at] = std::byte{1};
    EXPECT_FALSE(unpack_record(layout, b, 0, r.view())) << at;
  }
}

TEST(MessageRules, PackPulsesAllocatesNothing) {
  const Layout layout(example());
  const Bytes two = golden("two_sets");
  const Header header = unpack_header(two).value();
  auto r = read_two(layout, two);
  const auto views = r->views();
  Bytes out(kMaxBytes);
  std::size_t n = 0, read_back = 0;
  RecordStorage into(layout);
  {
    CountAllocations counting;
    for (int i = 0; i < 100; ++i) {
      n = pack_pulses(layout, header, views, out);
      read_back += unpack_record(layout, std::span(out).first(n), 1, into.view()) ? 1 : 0;
    }
    EXPECT_EQ(counting.count(), 0u);
  }
  EXPECT_EQ(n, two.size());
  EXPECT_EQ(read_back, 100u);
  {
    CountAllocations counting;  // and the counter counts
    static int* volatile kept;  // volatile: the compiler may not leave the pair out
    kept = new int(1);
    delete kept;
    EXPECT_EQ(counting.count(), 1u);
  }
}

TEST(MessageRules, PackPulsesKeepsTheHeadersRules) {
  const Table table = example();
  const Layout layout(table);
  const Bytes two = golden("two_sets");
  const Header header = unpack_header(two).value();
  auto r = read_two(layout, two);
  const auto views = r->views();
  Bytes out(kMaxBytes);
  ASSERT_EQ(pack_pulses(layout, header, views, out), two.size());
  Header h = header;
  h.kind = Kind::table;
  EXPECT_EQ(pack_pulses(layout, h, views, out), 0u);
  h = header;
  h.table_id ^= 1;
  EXPECT_EQ(pack_pulses(layout, h, views, out), 0u);
  h = header;
  h.flags = 2;
  EXPECT_EQ(pack_pulses(layout, h, views, out), 0u);
  EXPECT_EQ(pack_pulses(layout, header, views, std::span(out).first(two.size() - 1)), 0u);  // does not fit
  const std::array<RecordView, 2> oldest_first{views[1], views[0]};
  EXPECT_EQ(pack_pulses(layout, header, oldest_first, out), 0u);
  EXPECT_EQ(pack_pulses(layout, header, std::span<const RecordView>(), out), 0u);
  // A view whose spans are another layout's size.
  RecordView short_view = views[0];
  short_view.sound = short_view.sound.first(short_view.sound.size() - 1);
  EXPECT_EQ(pack_pulses(layout, header, std::span(&short_view, 1), out), 0u);
  // A table message's header must be the table's.
  Header th = header;
  th.kind = Kind::table;
  EXPECT_FALSE(pack_table(th, table).empty());
  th.table_id ^= 1;
  EXPECT_TRUE(pack_table(th, table).empty());
  // Pulses are read only by their own table's layout.
  Table other = table;
  other.signals.pop_back();
  const Layout other_layout(other);
  RecordStorage into(other_layout);
  EXPECT_FALSE(unpack_record(other_layout, two, 0, into.view()));
}

TEST(MessageRules, NamesAndLimits) {
  const Table base = example();
  auto refused = [](const Table& t) {
    Header h;
    h.kind = Kind::table;
    h.table_id = table_id(t);
    bool threw = false;
    try {
      Layout l(t);
    } catch (const std::invalid_argument&) {
      threw = true;
    }
    return h.table_id == 0 && table_json(t).empty() && threw;
  };
  Table t = base;
  t.signals = {std::string(16, 'x')};
  EXPECT_NE(table_id(t), 0u);
  for (const std::string& bad : {std::string(17, 'x'), std::string(""), std::string("tab\there"), std::string("\x7f"),
                                std::string("\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9"),
                                std::string("\xff"), std::string("\xc0\xaf"), std::string("\xed\xa0\x80"),
                                std::string("cut \xe2\x82"), std::string("\xf4\x90\x80\x80")}) {
    t = base;
    t.signals = {bad};
    EXPECT_TRUE(refused(t)) << bad;
  }
  t = base;
  t.signals = {"a", "a"};
  EXPECT_TRUE(refused(t));
  t = base;
  t.signals.clear();
  for (std::size_t i = 0; i <= kMaxSignals; ++i) t.signals.push_back("s" + std::to_string(i));
  EXPECT_TRUE(refused(t));
  t = base;
  t.sound.clear();
  for (std::size_t i = 0; i <= kMaxSound; ++i) t.sound.push_back("s" + std::to_string(i));
  EXPECT_TRUE(refused(t));
  t = base;
  t.cameras[0].keypoints.clear();
  for (std::size_t i = 0; i <= kMaxKeypoints; ++i) t.cameras[0].keypoints.push_back("k" + std::to_string(i));
  EXPECT_TRUE(refused(t));
  t = base;
  t.cameras[0].slot = 1;
  EXPECT_TRUE(refused(t));
  t = base;
  t.cameras[0].model.clear();
  EXPECT_TRUE(refused(t));
  t = base;
  t.cameras[0].model = std::string(65, 'm');
  EXPECT_TRUE(refused(t));
  t = base;
  t.cameras[0].role = t.cameras[1].role;
  EXPECT_TRUE(refused(t));
  t = base;
  t.pairs.push_back({"third", {0, 2}, {}});
  EXPECT_TRUE(refused(t));
  t = base;
  t.pairs = {{"same", {1, 1}, {}}};
  EXPECT_TRUE(refused(t));
  t = base;
  t.pairs = {{"far", {0, 5}, {}}};
  EXPECT_TRUE(refused(t));
  t = base;
  t.head.shape = std::string(65, 's');
  EXPECT_TRUE(refused(t));
  t = base;
  t.head.calibration = std::string(17, 'c');
  EXPECT_TRUE(refused(t));
  t = base;
  t.head = {"", ""};
  EXPECT_FALSE(refused(t));
  // Every limit at once, with names that escape to six bytes a character: past 8160 bytes of JSON.
  t = unpack_table(golden("largest_table")).value();
  ASSERT_NE(table_id(t), 0u);
  for (std::size_t i = 0; i < t.signals.size(); ++i)
    t.signals[i] = "\xc3\xa9\xc3\xa8" + std::to_string(1000 + i) + "\xc3\xa0\xc3\xa0\xc3\xa0\xc3\xa0";
  EXPECT_TRUE(refused(t));
}
