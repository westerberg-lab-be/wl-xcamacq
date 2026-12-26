// The head fit in C++ (include/xspectator/head_fit.hpp): the fast path's discipline, a head in a packed message, and what
// keeps a stale or a wrong head out. Its numbers are held to heads placed by hand and to the Python judge by
// tests/test_head_fit.py, through `xspectator_replay --head`.

#include <gtest/gtest.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <optional>
#include <random>
#include <string>
#include <vector>

#include "allocations.hpp"
#include "xspectator/calibration.hpp"
#include "xspectator/head_fit.hpp"
#include "xspectator/head_shape.hpp"
#include "xspectator/message.hpp"

using namespace xspectator;
using message::Status;

namespace {

constexpr std::array<std::size_t, 3> kFaces{0, 1, 4};
constexpr HeadSettings kSettings{0.5, 2.0, 6, 5.0, 200};
constexpr float kNaN = std::numeric_limits<float>::quiet_NaN();

Calibration example_calibration() {
  return Calibration::load(XSPECTATOR_TESTS "/fixtures/calibration/example.json",
                           {RigCamera{"face_left", "", 1520, 1520}, RigCamera{"face_right", "", 1520, 1520},
                            RigCamera{"body_left", "", 1920, 1200}, RigCamera{"body_right", "", 1920, 1200},
                            RigCamera{"face_front", "", 1224, 1024}});
}

/// The fixture's animal and cameras, and what the face cameras see of a head: every point, through the head as well.
struct Bench {
  Calibration calibration = example_calibration();
  Shape shape = Shape::load(XSPECTATOR_TESTS "/fixtures/head/shape.json");
  message::Table table = make_table();
  std::array<std::uint8_t, message::kSlots> measured{0, 0, static_cast<std::uint8_t>(Status::not_due),
                                                     static_cast<std::uint8_t>(Status::not_due), 0};

  message::Table make_table() const {
    message::Table out;
    const std::array<std::string, message::kSlots> roles{"face_left", "face_right", "body_left", "body_right", "face_front"};
    for (std::size_t k = 0; k < message::kSlots; ++k) out.cameras[k] = {static_cast<std::uint8_t>(k), roles[k], "sim@1", {}};
    for (const std::size_t k : kFaces)
      for (const HeadPoint& p : shape.points()) out.cameras[k].keypoints.push_back(p.name);
    out.head = {shape.label(), calibration.id()};
    return out;
  }

  /// The keypoints of a head turned by `turn` degrees about the vertical and shifted by `t`: each point is at R p + t.
  std::vector<message::Keypoint> seen(double turn, const Vec3& t) const {
    const double c = std::cos(turn / 57.29577951308232), s = std::sin(turn / 57.29577951308232);
    std::vector<message::Keypoint> out;
    for (const std::size_t k : kFaces)
      for (const HeadPoint& p : shape.points()) {
        Vec2 pixel{};
        const Vec3 at{c * p.mm[0] + s * p.mm[2] + t[0], p.mm[1] + t[1], c * p.mm[2] - s * p.mm[0] + t[2]};
        const bool there = calibration.project(k, at, pixel);
        out.push_back({static_cast<float>(pixel[0]), static_cast<float>(pixel[1]), there ? 1.0f : 0.0f});
      }
    return out;
  }
};

bool same(const message::Head& a, const message::Head& b) {
  const auto alike = [](const auto& x, const auto& y) {
    for (std::size_t i = 0; i < 3; ++i)
      if (!(x[i] == y[i] || (std::isnan(x[i]) && std::isnan(y[i])))) return false;
    return true;
  };
  return a.state == b.state && a.why == b.why && a.flags == b.flags && a.cameras == b.cameras && a.used == b.used &&
         a.left_out == b.left_out && alike(a.mm, b.mm) && alike(a.mm_error, b.mm_error) && alike(a.mm_fit, b.mm_fit) && alike(a.mm_noise, b.mm_noise) &&
         alike(a.deg, b.deg) && alike(a.deg_error, b.deg_error) && alike(a.deg_fit, b.deg_fit) && alike(a.deg_noise, b.deg_noise);
}

message::Head none(message::Why why) {
  message::Head out;
  out.why = static_cast<std::uint8_t>(why);
  return out;
}

}  // namespace

TEST(HeadFit, FindsAHeadPlacedByHand) {
  const Bench bench;
  HeadFit fit(bench.calibration, bench.shape, kSettings, bench.table);
  message::Head head;
  fit.fit(0, bench.seen(20, {5, -3, 8}), bench.measured, head);
  ASSERT_EQ(head.state, 0);
  EXPECT_EQ(head.cameras, 0b10011);
  EXPECT_NEAR(head.deg[0], 20, 0.01);
  EXPECT_NEAR(head.deg[1], 0, 0.01);
  EXPECT_NEAR(head.deg[2], 0, 0.01);
  EXPECT_NEAR(head.mm[0], 5, 0.01);
  EXPECT_NEAR(head.mm[1], -3, 0.01);
  EXPECT_NEAR(head.mm[2], 8, 0.01);
}

TEST(HeadFit, WhatItGivesIsAHeadTheMessageTakes) {
  // Packed and read back, measured and not: the packer refuses a head that breaks a rule of the contract.
  const Bench bench;
  HeadFit fit(bench.calibration, bench.shape, kSettings, bench.table);
  const message::Layout layout(bench.table);
  message::RecordStorage storage(layout), back(layout);
  message::RecordView& record = storage.view();
  message::Header header;
  header.kind = message::Kind::pulses;
  header.table_id = layout.table_id();
  std::vector<std::byte> bytes(4096);
  const std::vector<message::Keypoint> points = bench.seen(-30, {0, 4, 0});
  record.present = 0b10011;
  record.status = bench.measured;
  for (std::size_t slot = 0; slot < message::kSlots; ++slot)
    for (message::Keypoint& k : record.keypoints[slot]) k = {1, 1, 1};
  for (const bool there : {true, false}) {
    fit.fit(0, there ? points : std::vector<message::Keypoint>(points.size(), {kNaN, kNaN, 0}), bench.measured, record.head);
    EXPECT_EQ(record.head.state, there ? 0 : 2);
    const std::size_t length = message::pack_pulses(layout, header, {&record, 1}, bytes);
    ASSERT_GT(length, 0u);
    ASSERT_TRUE(message::unpack_record(layout, {bytes.data(), length}, 0, back.view()));
    EXPECT_TRUE(same(back.view().head, record.head));
  }
}

TEST(HeadFit, AllocatesNothingAndKeepsToItsRounds) {
  // Good points, points far off, points at random and none: whatever comes, nothing is allocated, no start takes more than
  // `rounds_most` rounds, and what goes out is a whole head or none.
  const Bench bench;
  std::mt19937 random(7);
  std::normal_distribution<float> noise(0, 2);
  std::uniform_real_distribution<float> anywhere(0, 1500), chance(0, 1);
  for (const int most : {1, 5, 200}) {
    HeadSettings settings = kSettings;
    settings.rounds_most = most;
    HeadFit fit(bench.calibration, bench.shape, settings, bench.table);
    int measured = 0, rounds = 0;
    for (int set = 0; set < 60; ++set) {
      std::vector<message::Keypoint> points = bench.seen(3.0 * set - 90, {0, 0, 0});
      for (message::Keypoint& k : points) {
        k.x += noise(random);
        k.y += noise(random);
        const float what = chance(random);
        if (set % 4 == 1 && what < 0.2f) {
          k.x = anywhere(random);
        } else if (set % 4 == 2) {
          k = {anywhere(random), anywhere(random), 1};
        } else if (set % 4 == 3 && what < 0.8f) {
          k = {kNaN, kNaN, 0};
        }
      }
      message::Head head;
      std::size_t asked = 0;
      {
        CountAllocations counted;
        fit.fit(static_cast<std::uint64_t>(set), points, bench.measured, head);
        asked = counted.count();
      }
      EXPECT_EQ(asked, 0u);
      EXPECT_LE(fit.rounds(), most);
      rounds = std::max(rounds, fit.rounds());
      if (head.state == 0) {
        ++measured;
        EXPECT_EQ(head.why, 0);
        for (std::size_t i = 0; i < 3; ++i) {
          EXPECT_TRUE(std::isfinite(head.mm[i]) && std::isfinite(head.deg[i]));
          EXPECT_TRUE(head.mm_noise[i] > 0 && head.deg_noise[i] > 0);
          EXPECT_TRUE(head.mm_fit[i] > head.mm_noise[i] && head.deg_fit[i] > head.deg_noise[i]);
          EXPECT_TRUE(head.mm_error[i] > head.mm_fit[i] && head.deg_error[i] > head.deg_fit[i]);
        }
      } else {
        EXPECT_TRUE(same(head, none(message::Why::likelihood)));
      }
    }
    EXPECT_GT(rounds, 0);
    if (most == 1) {
      EXPECT_EQ(measured, 0) << "nothing settles in one round";
    }
    if (most == 200) {
      EXPECT_GE(measured, 15);
    }
  }
}

TEST(HeadFit, AHeadIsNeverSentAgain) {
  // After a head measured, sets with nothing to go on: `out` still holds the head before, and all of it is written over.
  const Bench bench;
  HeadFit fit(bench.calibration, bench.shape, kSettings, bench.table);
  const std::vector<message::Keypoint> good = bench.seen(10, {0, 0, 0});
  std::vector<message::Keypoint> nothing = good;
  for (message::Keypoint& k : nothing) k = {kNaN, kNaN, 0};
  auto lost = bench.measured, blocked = bench.measured;
  for (const std::size_t k : kFaces) {
    lost[k] = static_cast<std::uint8_t>(Status::camera_lost);
    blocked[k] = static_cast<std::uint8_t>(Status::blocked);
  }
  message::Head head;
  const auto after_a_good_one = [&](const auto& points, const auto& status) {
    fit.fit(0, good, bench.measured, head);
    EXPECT_EQ(head.state, 0);
    fit.fit(1, points, status, head);
    return head;
  };
  EXPECT_TRUE(same(after_a_good_one(nothing, bench.measured), none(message::Why::likelihood)));
  EXPECT_TRUE(same(after_a_good_one(good, lost), none(message::Why::camera)));
  EXPECT_TRUE(same(after_a_good_one(good, blocked), none(message::Why::blocked)));
  const std::vector<message::Keypoint> short_one(good.begin(), good.end() - 1);
  EXPECT_TRUE(same(after_a_good_one(short_one, bench.measured), none(message::Why::model)));
}

TEST(HeadFit, WithSomethingMissingItSaysWhichAndNamesNoneInTheTable) {
  const Bench bench;
  message::Table table = bench.table;
  const std::vector<message::Keypoint> points = bench.seen(0, {0, 0, 0});
  const std::optional<HeadSettings> settings = kSettings;
  message::Head head;
  table.head.calibration = "";
  HeadFit(nullptr, &bench.shape, settings, table).fit(0, points, bench.measured, head);
  EXPECT_TRUE(same(head, none(message::Why::not_calibrated)));
  EXPECT_THROW(HeadFit(&bench.calibration, &bench.shape, settings, table), HeadFitError);
  HeadFit(&bench.calibration, &bench.shape, std::nullopt, bench.table).fit(0, points, bench.measured, head);
  EXPECT_TRUE(same(head, none(message::Why::not_set)));
  table = bench.table;
  table.head.shape = "";
  HeadFit(&bench.calibration, nullptr, settings, table).fit(0, points, bench.measured, head);
  EXPECT_TRUE(same(head, none(message::Why::not_set)));
}
