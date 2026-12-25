// One calibration for all cameras in C++ (include/xspectator/calibration.hpp): the signs, by points placed by hand; the
// file against a rig; the pairs' points in a packed message; and the fast path's discipline. Every function is also
// held to the Python judge by tests/test_calibration.py through tests/cpp/calibration_replay.cpp.

#include <gtest/gtest.h>

#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "allocations.hpp"
#include "xspectator/calibration.hpp"
#include "xspectator/message.hpp"
#include "xspectator/signals.hpp"

using namespace xspectator;

namespace {

const std::string kExample = XSPECTATOR_TESTS "/fixtures/calibration/example.json";
constexpr std::size_t kLeft = 0, kFront = 4;

RigCameras example_rig() {
  return {RigCamera{"face_left", "", 1520, 1520}, RigCamera{"face_right", "", 1520, 1520},
          RigCamera{"body_left", "", 1920, 1200}, RigCamera{"body_right", "", 1920, 1200},
          RigCamera{"face_front", "", 1224, 1024}};
}
Calibration example() { return Calibration::load(kExample, example_rig()); }

/// The example with a plain, level front camera on the z axis, 600 mm before the eyes: f 1000 px, middle (500, 400).
CalibrationData with_plain_front() {
  CalibrationData data = example().data();
  CalibratedCamera& c = data.cameras[kFront];
  c.fx = c.fy = 1000;
  c.cx = 500;
  c.cy = 400;
  c.k1 = c.k2 = c.p1 = c.p2 = c.k3 = 0;
  c.R = {Vec3{1, 0, 0}, Vec3{0, -1, 0}, Vec3{0, 0, -1}};
  c.t = {0, 0, 600};
  return data;
}

template <class Make>
std::string refused_by(Make make) {
  try {
    make();
  } catch (const CalibrationError& e) {
    return e.key();
  }
  return "nothing";
}

message::Table pair_table(const std::string& calibration) {
  message::Table table;
  const RigCameras rig = example_rig();
  for (std::size_t k = 0; k < message::kSlots; ++k)
    table.cameras[k] = {static_cast<std::uint8_t>(k), rig[k].role, "truth@1", {"eye_l", "nose"}};
  table.cameras[1].keypoints = {"nose", "eye_l"};
  table.pairs = {{"face", {0, 1}, {"eye_l", "nose"}}, {"body", {2, 3}, {"nose"}}};
  table.head.calibration = calibration;
  return table;
}

}  // namespace

TEST(Calibration, APointToTheAnimalsLeftIsSeenThere) {
  // The design's §4: x to the animal's left, y up, z to the screen. By hand: 1000 * 50 / 600 = 83.333.
  const Calibration c(with_plain_front());
  Vec2 left{}, up{}, near{};
  ASSERT_TRUE(c.project(kFront, {50, 0, 0}, left));
  ASSERT_TRUE(c.project(kFront, {0, 50, 0}, up));
  ASSERT_TRUE(c.project(kFront, {50, 0, 100}, near));
  EXPECT_NEAR(left[0], 500 + 1000 * 50 / 600.0, 1e-9);
  EXPECT_NEAR(left[1], 400, 1e-9);
  EXPECT_NEAR(up[0], 500, 1e-9);
  EXPECT_NEAR(up[1], 400 - 1000 * 50 / 600.0, 1e-9);
  EXPECT_NEAR(near[0], 600, 1e-9);

  CalibrationData mirrored = with_plain_front();
  mirrored.cameras[kFront].R[0] = {-1, 0, 0};
  EXPECT_EQ(refused_by([&] { Calibration{mirrored}; }), "cameras[4].R");
}

TEST(Calibration, TheScreenIsAsTheAnimalSeesIt) {
  const Calibration c = example();
  Vec2 mm{};
  ASSERT_TRUE(c.meet_screen({0, 0, 0}, {-0.1, 0, 1}, mm));  // toward the animal's right
  EXPECT_NEAR(mm[0], 57, 1e-9);
  EXPECT_NEAR(mm[1], 0, 1e-9);
  ASSERT_TRUE(c.meet_screen({0, 0, 0}, {0, 0.1, 1}, mm));
  EXPECT_NEAR(mm[0], 0, 1e-9);
  EXPECT_NEAR(mm[1], 57, 1e-9);
  mm = {1, 2};
  EXPECT_FALSE(c.meet_screen({0, 0, 0}, {0, 0, -1}, mm));
  EXPECT_FALSE(c.meet_screen({0, 0, 0}, {1, 0, 0}, mm));
  EXPECT_EQ(mm, (Vec2{1, 2})) << "nothing is written where there is no answer";

  CalibrationData turned = with_plain_front();
  std::swap(turned.screen[0], turned.screen[1]);
  std::swap(turned.screen[2], turned.screen[3]);
  EXPECT_EQ(refused_by([&] { Calibration{turned}; }), "screen");
}

TEST(Calibration, ACalibrationOfAnotherRigIsRefused) {
  EXPECT_EQ(refused_by([] { example(); }), "nothing");
  RigCameras rig = example_rig();
  rig[2].serial = "B-2";
  EXPECT_EQ(refused_by([&] { Calibration::load(kExample, rig); }), "cameras[2].serial");
  rig = example_rig();
  rig[0].role = "face_right";
  EXPECT_EQ(refused_by([&] { Calibration::load(kExample, rig); }), "cameras[0].role");
  rig = example_rig();
  rig[1].width_px = 1920;
  EXPECT_EQ(refused_by([&] { Calibration::load(kExample, rig); }), "cameras[1].width_px");
  rig = example_rig();
  rig[4].height_px = 1200;
  EXPECT_EQ(refused_by([&] { Calibration::load(kExample, rig); }), "cameras[4].height_px");
}

TEST(Calibration, NoAnswerWritesNothing) {
  const Calibration c = example();
  Vec2 pixel{1, 2};
  EXPECT_FALSE(c.project(kFront, {0, 600, 1300}, pixel)) << "behind the front camera";
  EXPECT_EQ(pixel, (Vec2{1, 2}));
  Vec2 at{};
  ASSERT_TRUE(c.project(kLeft, {0, 0, 0}, at));
  const std::array<Seen, 2> twice{Seen{kLeft, at[0], at[1], 1.0}, Seen{kLeft, at[0] + 300, at[1], 1.0}};
  Vec3 point{1, 2, 3}, error{4, 5, 6};
  EXPECT_FALSE(c.triangulate(twice, point, error));
  EXPECT_FALSE(c.triangulate(std::span(twice).first(1), point, error));
  EXPECT_FALSE(c.triangulate({}, point, error));
  EXPECT_EQ(point, (Vec3{1, 2, 3}));
  EXPECT_EQ(error, (Vec3{4, 5, 6}));
}

TEST(Calibration, ThePairsPointsInTheMessageComeFromIt) {
  const Calibration c = example();
  const message::Table table = pair_table(c.id());
  const message::Layout layout(table);
  message::RecordStorage storage(layout), read(layout);
  message::RecordView& view = storage.view();
  const Vec3 eye{15, 2, -3}, nose{1, -30, 25};
  view.present = 0x1F;
  for (std::size_t slot = 0; slot < message::kSlots; ++slot)
    for (std::size_t k = 0; k < 2; ++k) {
      Vec2 at{};
      ASSERT_TRUE(c.project(slot, table.cameras[slot].keypoints[k] == "nose" ? nose : eye, at));
      view.keypoints[slot][k] = {static_cast<float>(at[0]), static_cast<float>(at[1]), 0.9f};
    }
  message::Header header;
  header.run = 1;
  header.table_id = layout.table_id();
  std::vector<std::byte> bytes(message::kMaxBytes);
  const auto sent = [&](const PairPoints& points) {
    points.step(view);
    const std::size_t size = message::pack_pulses(layout, header, std::span<const message::RecordView>(&view, 1), bytes);
    return size > 0 && message::unpack_record(layout, std::span<const std::byte>(bytes).first(size), 0, read.view());
  };

  const PairPoints points(&c, table, 0.5, 10.0);
  ASSERT_TRUE(sent(points));
  const auto near = [](const message::Point& p, const Vec3& want) {
    return std::abs(p.x - want[0]) < 0.001 && std::abs(p.y - want[1]) < 0.001 && std::abs(p.z - want[2]) < 0.001;
  };
  EXPECT_TRUE(near(read.view().points[0][0], eye));
  EXPECT_TRUE(near(read.view().points[0][1], nose));
  EXPECT_TRUE(near(read.view().points[1][0], nose));

  view.keypoints[1][0].likelihood = 0.4f;  // the right camera's nose
  ASSERT_TRUE(sent(points));
  EXPECT_TRUE(near(read.view().points[0][0], eye));
  EXPECT_TRUE(std::isnan(read.view().points[0][1].x)) << "never the last place";

  ASSERT_TRUE(sent(PairPoints(nullptr, table, std::nullopt, 10.0)));
  for (const auto& pair : read.view().points)
    for (const message::Point& p : pair) EXPECT_TRUE(std::isnan(p.x) && std::isnan(p.y) && std::isnan(p.z));

  EXPECT_EQ(refused_by([&] { PairPoints(&c, table, std::nullopt, 10.0); }), "pairs.floor");
  EXPECT_EQ(refused_by([&] { PairPoints(&c, table, 0.5, std::nullopt); }), "pairs.far_off");
  EXPECT_EQ(refused_by([&] { PairPoints(&c, pair_table("another"), 0.5, 10.0); }), "head.calibration");
  message::Table lacking = table;
  lacking.cameras[1].keypoints = {"eye_l"};
  EXPECT_EQ(refused_by([&] { PairPoints(&c, lacking, 0.5, 10.0); }), "pairs.face");
}

TEST(Calibration, ASwappedPointWhoseLinesMissIsNotGiven) {
  // The two eyes of a tilted head, swapped in the right camera: the lines miss by far more than 10 errors.
  const Calibration c = example();
  const message::Table table = pair_table(c.id());
  message::RecordStorage storage{message::Layout(table)};
  message::RecordView& view = storage.view();
  const Vec3 eye{15, 4, 0}, other{-15, -4, 0};
  const auto put = [&](std::size_t slot, std::size_t k, const Vec3& place) {
    Vec2 at{};
    ASSERT_TRUE(c.project(slot, place, at));
    view.keypoints[slot][k] = {static_cast<float>(at[0]), static_cast<float>(at[1]), 0.9f};
  };
  for (std::size_t slot = 0; slot < message::kSlots; ++slot)
    for (std::size_t k = 0; k < 2; ++k) put(slot, k, table.cameras[slot].keypoints[k] == "eye_l" ? eye : other);
  const PairPoints points(&c, table, 0.5, 10.0);
  points.step(view);
  EXPECT_NEAR(view.points[0][0].x, 15, 0.001);
  std::swap(view.keypoints[1][0], view.keypoints[1][1]);
  points.step(view);
  EXPECT_TRUE(std::isnan(view.points[0][0].x) && std::isnan(view.points[0][1].x));
}

TEST(Calibration, ThePairsSettingsAreTheSignalFiles) {
  const auto path = std::filesystem::temp_directory_path() /
                    ("xspectator-pairs-" + std::to_string(::testing::UnitTest::GetInstance()->random_seed()) + "-" +
                     std::to_string(reinterpret_cast<std::uintptr_t>(&kExample)) + ".toml");
  const std::string sound =
      "[sound]\nwindow_ms = 10.0\nshaking_high_pass_hz = 100.0\nsentinel_tolerance_v = 0.05\nsentinel_hold_ms = 20.0\n";
  const auto key_of = [&](const std::string& text) -> std::string {
    std::ofstream(path) << sound << text;
    try {
      const SignalSet set = load_signals(path.string(), pair_table(""));
      return set.pairs_floor && set.pairs_far_off
                 ? std::to_string(*set.pairs_floor) + " " + std::to_string(*set.pairs_far_off)
                 : "none";
    } catch (const SignalsError& e) {
      return e.key();
    }
  };
  EXPECT_EQ(key_of(""), "none");
  EXPECT_EQ(key_of("[pairs]\nfloor = 0.5\nfar_off = 8.0\n"), "0.500000 8.000000");
  EXPECT_EQ(key_of("[pairs]\n"), "pairs.floor");
  EXPECT_EQ(key_of("[pairs]\nfloor = 0.5\n"), "pairs.far_off");
  EXPECT_EQ(key_of("[pairs]\nfloor = 0.5\nfar_off = 0\n"), "pairs.far_off");
  EXPECT_EQ(key_of("[pairs]\nfloor = 1.5\nfar_off = 8.0\n"), "pairs.floor");
  EXPECT_EQ(key_of("[pairs]\nfloor = 0.5\nfar_off = 8.0\nroof = 1\n"), "pairs.roof");
  std::filesystem::remove(path);
}

TEST(Calibration, NothingIsAllocatedAfterOpen) {
  const Calibration c = example();
  const message::Table table = pair_table(c.id());
  const message::Layout layout(table);
  message::RecordStorage storage(layout);
  const PairPoints points(&c, table, 0.5, 10.0);
  std::array<Seen, message::kSlots> seen{};
  Vec3 point{}, error{}, from{}, to{};
  Vec2 pixel{}, mm{};
  std::size_t answers = 0;
  std::size_t counted = 0;
  {
    CountAllocations count;
    for (std::size_t slot = 0; slot < message::kSlots; ++slot) {
      answers += c.project(slot, {10, 5, 20}, pixel) ? 1 : 0;
      answers += c.ray(slot, pixel, from, to) ? 1 : 0;
      seen[slot] = {slot, pixel[0], pixel[1], 1.0};
      for (message::Keypoint& k : storage.view().keypoints[slot])
        k = {static_cast<float>(pixel[0]), static_cast<float>(pixel[1]), 0.9f};
    }
    answers += c.triangulate(seen, point, error) ? 1 : 0;
    answers += c.meet_screen({0, 0, 0}, {0, 0, 1}, mm) ? 1 : 0;
    points.step(storage.view());
    counted = count.count();
  }
  EXPECT_EQ(counted, 0u);
  EXPECT_EQ(answers, 12u);
  EXPECT_NEAR(point[0], 10, 1e-6);
  EXPECT_NEAR(storage.view().points[0][0].z, 20, 0.001);
}
