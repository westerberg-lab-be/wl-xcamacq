// The signals and the state that read the head, in C++ (include/xspectator/signals.hpp, states.hpp): `step`'s discipline over
// a head that turns, stops and is lost. Every state is also held to the Python judge by tests/test_head_signals.py and
// tests/test_looking_away.py, through `xspectator_replay`.

#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <span>
#include <string>
#include <vector>

#include "allocations.hpp"
#include "xspectator/calibration.hpp"
#include "xspectator/head_shape.hpp"
#include "xspectator/lines.hpp"
#include "xspectator/message.hpp"
#include "xspectator/signals.hpp"
#include "xspectator/states.hpp"

using namespace xspectator;

namespace {

const std::string kFixtures = XSPECTATOR_TESTS "/fixtures";
constexpr std::array<const char*, 9> kNames{"facing_screen", "facing_target", "still", "in_place", "turning",
                                            "turning_toward", "turning_away", "turned_left", "turned_right"};

struct Bench {
  Calibration calibration = Calibration::load(
      kFixtures + "/calibration/example.json",
      {RigCamera{"face_left", "", 1520, 1520}, RigCamera{"face_right", "", 1520, 1520}, RigCamera{"body_left", "", 1920, 1200},
       RigCamera{"body_right", "", 1920, 1200}, RigCamera{"face_front", "", 1224, 1024}});
  Shape shape = Shape::load(kFixtures + "/head/shape.json");
  message::Table table = make_table();
  SignalSet set = load_signals(kFixtures + "/signals/head.toml", table);
  SignalsRig rig{{1, 1, 1, 1, 1}, &calibration, &shape};
  std::vector<message::Keypoint> keypoints{set.keypoints, message::Keypoint{100.0f, 100.0f, 1.0f}};
  std::array<std::uint8_t, message::kSlots> status{0, 0, 5, 5, 0};

  message::Table make_table() const {
    message::Table out;
    const std::array<const char*, message::kSlots> roles{"face_left", "face_right", "body_left", "body_right", "face_front"};
    for (std::size_t k = 0; k < message::kSlots; ++k) {
      out.cameras[k] = {static_cast<std::uint8_t>(k), roles[k], "sim@1", {}};
      if (k == 2 || k == 3) continue;
      for (const HeadPoint& p : shape.points()) out.cameras[k].keypoints.push_back(p.name);
    }
    for (const char* name : kNames) out.signals.emplace_back(name);
    out.head = {shape.label(), calibration.id()};
    return out;
  }
  std::span<const std::uint8_t, message::kSlots> seen() const { return std::span<const std::uint8_t, message::kSlots>(status); }
};

message::Head turned(float turn) {
  message::Head head;
  head.state = 0;
  head.why = 0;
  head.mm = {0, 0, 0};
  head.mm_error = head.mm_fit = head.mm_noise = {0.2f, 0.2f, 0.2f};
  head.deg = {turn, 0, 0};
  head.deg_error = head.deg_fit = head.deg_noise = {0.8f, 0.8f, 0.8f};
  return head;
}

message::Head lost() {
  message::Head head;
  head.why = 7;
  return head;
}

}  // namespace

TEST(HeadSignals, AllocateNothingNorDoesTheStateFromThem) {
  Bench bench;
  Signals signals(bench.set, 100, bench.rig);
  Lines lines(bench.set);
  States states(load_states(kFixtures + "/states/head.toml", bench.table, bench.set), {}, 100, bench.rig);
  std::vector<message::SignalState> out(kNames.size());
  std::vector<Line> drawn(kNames.size());
  message::RecordView view;
  view.status = bench.status;
  for (std::size_t slot = 0, from = 0; slot < message::kSlots; ++slot) {
    const std::size_t n = bench.table.cameras[slot].keypoints.size();
    view.keypoints[slot] = std::span(bench.keypoints).subspan(from, n);
    from += n;
  }
  view.signals = out;
  std::size_t away = 0;
  {
    CountAllocations counted(true);
    for (std::uint64_t set = 0; set < 4000; ++set) {
      if (set % 97 == 0) continue;  // sets that never came
      const double turn = 120 * std::sin(static_cast<double>(set) / 200);
      view.set = set;
      view.head = std::abs(turn) > 110 || set % 50 == 0 ? lost() : turned(static_cast<float>(turn));
      signals.step(set, bench.keypoints, bench.seen(), view.head, {}, out);
      lines.step(bench.keypoints, bench.seen(), {}, drawn);
      states.step(view);
      away += states.now()[2].state == 1 ? 1 : 0;
    }
    EXPECT_EQ(counted.count(), 0U);
  }
  EXPECT_GT(away, 100U);
}

TEST(HeadSignals, ResetForgetsTheHeadsAndTheLastDirection) {
  Bench bench;
  Signals signals(bench.set, 100, bench.rig);
  std::vector<message::SignalState> out(kNames.size());
  const auto step = [&](std::uint64_t set, const message::Head& head) {
    signals.step(set, bench.keypoints, bench.seen(), head, {}, out);
  };
  for (auto& k : std::span(bench.keypoints).subspan(bench.shape.points().size())) k.likelihood = 0;  // the left camera's alone
  for (std::uint64_t set = 0; set < 30; ++set) step(set, turned(80));
  EXPECT_EQ(out[2].state, 1);  // still
  step(30, lost());
  EXPECT_EQ(out[7].state, 1);  // turned_left
  signals.reset();
  step(31, lost());
  EXPECT_EQ(out[7].state, 2);
  step(32, turned(80));
  EXPECT_EQ(out[2].state, 2);
}

TEST(HeadSignals, ACameraThatIsNeverDueIsRefused) {
  Bench bench;
  bench.rig.every[1] = 0;
  EXPECT_THROW(Signals(bench.set, 100, bench.rig), std::invalid_argument);
}
