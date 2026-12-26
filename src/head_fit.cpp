// The head's place and direction by least squares (docs/contracts/head-fit.md). wl_xspectator/headref.py is the judge:
// the same sum, limits and reasons, solved its own way.

#include "xspectator/head_fit.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <limits>
#include <numbers>

namespace xspectator {

namespace {

using message::kSlots;
using message::Status;
using message::Why;

constexpr double kInfinite = std::numeric_limits<double>::infinity();
constexpr double kDegrees = 180.0 / std::numbers::pi;
/// While the fit still looks for the far-off spots, this share of its errors is near enough.
constexpr double kNearlySettled = 1e-2;
/// How much of its hold along its line a far spot keeps in the rounds' matrix near the end, so that a few near ones can always
/// solve it. It changes the number of rounds, never where they end.
constexpr double kStillHeld = 0.05;

double dot(const Vec3& a, const Vec3& b) noexcept { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
Vec3 cross(const Vec3& a, const Vec3& b) noexcept {
  return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
Vec3 times(const Mat3& m, const Vec3& v) noexcept { return {dot(m[0], v), dot(m[1], v), dot(m[2], v)}; }
Mat3 times(const Mat3& a, const Mat3& b) noexcept {
  Mat3 out{};
  for (std::size_t i = 0; i < 3; ++i)
    for (std::size_t j = 0; j < 3; ++j) out[i][j] = a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j];
  return out;
}

/// The rotation by the vector `w`, radians (Rodrigues' formula).
Mat3 small_turn(const Vec3& w) noexcept {
  const double angle = std::sqrt(dot(w, w));
  const double a = angle < 1e-9 ? 1.0 : std::sin(angle) / angle;
  const double half = angle < 1e-9 ? 1.0 : std::sin(angle / 2) / (angle / 2);
  const double b = half * half / 2;
  Mat3 out{};
  for (std::size_t i = 0; i < 3; ++i)
    for (std::size_t j = 0; j < 3; ++j) out[i][j] = (i == j ? 1 - b * dot(w, w) : 0) + b * w[i] * w[j];
  out[0][1] -= a * w[2];
  out[0][2] += a * w[1];
  out[1][0] += a * w[2];
  out[1][2] -= a * w[0];
  out[2][0] -= a * w[1];
  out[2][1] += a * w[0];
  return out;
}

/// Its rows made right angles of length 1 again: many small turns round off.
Mat3 straightened(const Mat3& m) noexcept {
  Vec3 x = m[0], y = m[1];
  const double wide = std::sqrt(dot(x, x));
  for (double& v : x) v /= wide;
  const double along = dot(x, y);
  for (std::size_t i = 0; i < 3; ++i) y[i] -= along * x[i];
  const double high = std::sqrt(dot(y, y));
  for (double& v : y) v /= high;
  return {x, y, cross(x, y)};
}

/// R = Ry(turn) Rx(-nod) Rz(tilt), written out; degrees.
Mat3 rotation(double turn, double nod, double tilt) noexcept {
  const double ct = std::cos(turn / kDegrees), st = std::sin(turn / kDegrees);
  const double cn = std::cos(nod / kDegrees), sn = std::sin(nod / kDegrees);
  const double ci = std::cos(tilt / kDegrees), si = std::sin(tilt / kDegrees);
  return {Vec3{ct * ci - st * sn * si, -ct * si - st * sn * ci, st * cn}, Vec3{cn * si, cn * ci, sn},
          Vec3{-st * ci - ct * sn * si, st * si - ct * sn * ci, ct * cn}};
}

/// L with L L^T = m, m symmetric. False when m does not hold every direction.
template <std::size_t N>
bool halved(const std::array<std::array<double, N>, N>& m, std::array<std::array<double, N>, N>& L) noexcept {
  for (std::size_t j = 0; j < N; ++j) {
    double rest = m[j][j];
    for (std::size_t k = 0; k < j; ++k) rest -= L[j][k] * L[j][k];
    if (!(rest > 1e-12 * m[j][j])) return false;  // NaN too
    L[j][j] = std::sqrt(rest);
    for (std::size_t i = j + 1; i < N; ++i) {
      double v = m[i][j];
      for (std::size_t k = 0; k < j; ++k) v -= L[i][k] * L[j][k];
      L[i][j] = v / L[j][j];
    }
  }
  return true;
}

/// x with L L^T x = b.
template <std::size_t N>
std::array<double, N> solved(const std::array<std::array<double, N>, N>& L, std::array<double, N> b) noexcept {
  for (std::size_t i = 0; i < N; ++i) {
    for (std::size_t k = 0; k < i; ++k) b[i] -= L[i][k] * b[k];
    b[i] /= L[i][i];
  }
  for (std::size_t i = N; i-- > 0;) {
    for (std::size_t k = i + 1; k < N; ++k) b[i] -= L[k][i] * b[k];
    b[i] /= L[i][i];
  }
  return b;
}

/// The mirror across the plane at a right angle to `n`, of length 1.
Mat3 mirror(const Vec3& n) noexcept {
  Mat3 out{};
  for (std::size_t i = 0; i < 3; ++i)
    for (std::size_t j = 0; j < 3; ++j) out[i][j] = (i == j ? 1.0 : 0.0) - 2 * n[i] * n[j];
  return out;
}

/// The direction in which a symmetric matrix is least, of length 1 (Jacobi's turns; eight sweeps are far more than three
/// rows need).
Vec3 thinnest(Mat3 m) noexcept {
  Mat3 axes{Vec3{1, 0, 0}, Vec3{0, 1, 0}, Vec3{0, 0, 1}};  // columns
  for (int sweep = 0; sweep < 8; ++sweep)
    for (std::size_t a = 0; a < 2; ++a)
      for (std::size_t b = a + 1; b < 3; ++b) {
        if (m[a][b] == 0) continue;
        const double angle = std::atan2(2 * m[a][b], m[a][a] - m[b][b]) / 2;
        const double c = std::cos(angle), s = std::sin(angle);
        for (std::size_t k = 0; k < 3; ++k) {
          const double x = m[k][a], y = m[k][b];
          m[k][a] = c * x + s * y;
          m[k][b] = c * y - s * x;
        }
        for (std::size_t k = 0; k < 3; ++k) {
          const double x = m[a][k], y = m[b][k];
          m[a][k] = c * x + s * y;
          m[b][k] = c * y - s * x;
          const double u = axes[k][a], v = axes[k][b];
          axes[k][a] = c * u + s * v;
          axes[k][b] = c * v - s * u;
        }
      }
  std::size_t least = 0;
  for (std::size_t i = 1; i < 3; ++i)
    if (m[i][i] < m[least][least]) least = i;
  return {axes[0][least], axes[1][least], axes[2][least]};
}

/// Turn, nod and tilt of a rotation, degrees.
Vec3 angles(const Mat3& R) noexcept {
  return {std::atan2(R[0][2], R[2][2]) * kDegrees, std::asin(std::clamp(R[1][2], -1.0, 1.0)) * kDegrees,
          std::atan2(R[1][0], R[1][1]) * kDegrees};
}

/// The reason a slot that was not measured gives; 0 for one not due, which is no reason.
std::uint8_t why_of(std::uint8_t status) noexcept {
  switch (static_cast<Status>(status)) {
    case Status::measured:
    case Status::not_due: return 0;
    case Status::lamp_wrong: return static_cast<std::uint8_t>(Why::lamp);
    case Status::no_model: return static_cast<std::uint8_t>(Why::model);
    case Status::blocked: return static_cast<std::uint8_t>(Why::blocked);
    default: return static_cast<std::uint8_t>(Why::camera);
  }
}

}  // namespace

// ---- At open --------------------------------------------------------------------------------------------------------

HeadFit::HeadFit(const Calibration& calibration, const Shape& shape, const HeadSettings& settings,
                 const message::Table& table)
    : HeadFit(&calibration, &shape, std::optional<HeadSettings>(settings), table) {}

HeadFit::HeadFit(const Calibration* calibration, const Shape* shape, const std::optional<HeadSettings>& settings,
                 const message::Table& table) {
  const auto fail = [](const std::string& key, const std::string& why) { throw HeadFitError(key + ": " + why, key); };
  if (settings) {
    const HeadSettings& s = *settings;
    if (!(s.likelihood_floor >= 0 && s.likelihood_floor <= 1)) fail("head.likelihood_floor", "is not from 0 to 1");
    if (!(std::isfinite(s.point_px) && s.point_px > 0)) fail("head.point_px", "is not above 0");
    if (!(s.points_least >= kLeastHeadPoints && s.points_least <= message::kMaxKeypoints))
      fail("head.points_least", "is not from 4 to 36");
    if (!(std::isfinite(s.far_off) && s.far_off > kPullsLess)) fail("head.far_off", "is not above 2");
    if (!(s.rounds_most >= 1 && s.rounds_most <= kMostRounds)) fail("head.rounds_most", "is not from 1 to 1000");
    settings_ = s;
  }
  const std::string id = calibration ? calibration->id() : "", label = shape ? shape->label() : "";
  if (table.head.calibration != id)
    fail("head.calibration", "in the message's table is '" + table.head.calibration + "', not '" + id + "'");
  if (table.head.shape != label)
    fail("head.shape", "in the message's table is '" + table.head.shape + "', not '" + label + "'");
  if (shape && shape->provisional()) flags_ = message::kHeadProvisional;
  if (!calibration || !shape || !settings) {
    missing_ = static_cast<std::uint8_t>(calibration ? Why::not_set : Why::not_calibrated);
    return;
  }

  calibration_ = *calibration;
  points_ = shape->points();
  place_mm_ = calibration->data().place_error_mm;
  direction_deg_ = calibration->data().direction_error_deg;
  zero_deg_ = {shape->zero_error_deg()[1], shape->zero_error_deg()[0], shape->zero_error_deg()[2]};
  zero_mm_ = shape->zero_error_mm();
  for (const HeadPoint& p : points_) middle_mm_ = std::max(middle_mm_, std::sqrt(dot(p.mm, p.mm)) / 2);
  std::vector<bool> known(points_.size(), false);
  for (std::size_t slot = 0; slot < kSlots; ++slot) {
    const message::CameraEntry& camera = table.cameras[slot];
    const std::string& role = calibration->data().cameras[slot].role;
    if (camera.role != role)
      fail("cameras[" + std::to_string(slot) + "].role", "in the message's table is '" + camera.role + "', not '" + role + "'");
    face_[slot] = role == "face_left" || role == "face_right" || role == "face_front";
    for (std::size_t k = 0; face_[slot] && k < camera.keypoints.size(); ++k)
      for (std::size_t p = 0; p < points_.size(); ++p)
        if (points_[p].name == camera.keypoints[k]) {
          sources_.push_back({slot, keypoints_ + k, p});
          known[p] = true;
        }
    keypoints_ += camera.keypoints.size();
  }
  if (sources_.size() > kMostSpots) fail("cameras", "name a keypoint twice");
  for (std::size_t slot = 0; slot < kSlots; ++slot) {
    const CalibratedCamera& c = calibration->data().cameras[slot];
    for (std::size_t i = 0; i < 3; ++i)
      centers_[slot][i] = -(c.R[0][i] * c.t[0] + c.R[1][i] * c.t[1] + c.R[2][i] * c.t[2]);
  }
  std::string unknown;
  for (std::size_t p = 0; p < points_.size(); ++p)
    if (!known[p]) unknown += (unknown.empty() ? "" : ", ") + points_[p].name;
  const auto left = static_cast<std::size_t>(std::count(known.begin(), known.end(), true));
  if (left < settings_.points_least)
    fail("head.points_least", "is " + std::to_string(settings_.points_least) + ", but the face cameras' models know only " +
                                  std::to_string(left) + " of the shape's points; none knows " + unknown);
}

// ---- The least squares ----------------------------------------------------------------------------------------------

/// Where the pose puts every spot, and what that leaves. False when a camera cannot see one of them there.
bool HeadFit::look(const Pose& pose, Look& out) const noexcept {
  bool all = true;
  for (std::size_t i = 0; i < count_; ++i) {
    const Spot& s = spots_[i];
    const HeadPoint& p = points_[s.point];
    const Vec3 turned = times(pose.R, p.mm);
    Vec2 at{};
    std::array<Vec3, 2>& by = out.by[i];
    out.seen[i] = calibration_->project(s.slot, {turned[0] + pose.t[0], turned[1] + pose.t[1], turned[2] + pose.t[2]}, at, by);
    if (!out.seen[i]) {
      all = false;
      continue;
    }
    out.off[i] = {s.pixel[0] - at[0], s.pixel[1] - at[1]};
    // The shape's error as this camera sees it: px per mm, the root mean square of the two directions.
    const double px_per_mm2 = (dot(by[0], by[0]) + dot(by[1], by[1])) / 2;
    out.sigma[i] = std::sqrt(settings_.point_px * settings_.point_px + p.error_mm * p.error_mm * px_per_mm2);
    for (std::size_t row = 0; row < 2; ++row) {
      const Vec3 by_turn = cross(turned, by[row]);  // by . (w x turned) = w . (turned x by)
      for (std::size_t j = 0; j < 3; ++j) {
        out.by_pose[i][row][j] = by_turn[j];
        out.by_pose[i][row][3 + j] = by[row][j];
      }
    }
  }
  return all;
}

/// How far a spot is from where the pose puts it, in its errors.
double HeadFit::far(const Look& look, std::size_t i, double sigma) const noexcept {
  return look.seen[i] ? std::hypot(look.off[i][0], look.off[i][1]) / sigma : kInfinite;
}

/// The sum of squares of the kept spots, in the errors that `by` gave them, growing only in line with the distance beyond
/// `pulls_less` (Huber's).
double HeadFit::cost(const Look& look, const Look& by, const Kept& kept, double pulls_less) const noexcept {
  double out = 0;
  for (std::size_t i = 0; i < count_; ++i) {
    if (!kept[i]) continue;
    const double off = far(look, i, by.sigma[i]), near = std::min(off, pulls_less);
    out += near * (2 * off - near);
  }
  return out;
}

/// The sum's slope by the six numbers, turned about (`toward`), and how that slope changes (`normal`). A spot that pulls no
/// harder with its distance does not hold the head along the line to it, only across it. Said so (`near_end`), the last rounds are
/// few; far from the end it would send the head too far.
void HeadFit::sum(const Look& look, const Kept& kept, double pulls_less, bool near_end, Mat6& normal, Vec6& toward) const noexcept {
  normal = {};
  toward = {};
  for (std::size_t i = 0; i < count_; ++i) {
    if (!kept[i]) continue;
    const double off = far(look, i, look.sigma[i]);
    const double weight = (off > pulls_less ? pulls_less / off : 1.0) / (look.sigma[i] * look.sigma[i]);
    for (std::size_t row = 0; row < 2; ++row) {
      const Vec6& by = look.by_pose[i][row];
      for (std::size_t a = 0; a < 6; ++a) {
        toward[a] += weight * by[a] * look.off[i][row];
        for (std::size_t b = 0; b <= a; ++b) normal[a][b] += weight * by[a] * by[b];
      }
    }
    if (!near_end || off <= pulls_less) continue;
    const Vec2& to = look.off[i];
    const double length = std::hypot(to[0], to[1]);
    Vec6 along;
    for (std::size_t a = 0; a < 6; ++a)
      along[a] = (to[0] * look.by_pose[i][0][a] + to[1] * look.by_pose[i][1][a]) / length;
    for (std::size_t a = 0; a < 6; ++a)
      for (std::size_t b = 0; b <= a; ++b) normal[a][b] -= (1 - kStillHeld) * weight * along[a] * along[b];
  }
  for (std::size_t a = 0; a < 6; ++a)
    for (std::size_t b = a + 1; b < 6; ++b) normal[a][b] = normal[b][a];
}

/// Moves the pose to the least sum of squares near it (Levenberg and Marquardt's rounds). False when it has not settled
/// within the rounds left to this start, or a direction is not held.
bool HeadFit::settle(Pose& pose, const Kept& kept, double pulls_less, int& rounds) noexcept {
  std::size_t here = 0;
  const auto usable = [&](const Look& look) {
    for (std::size_t i = 0; i < count_; ++i)
      if (kept[i] && !look.seen[i]) return false;
    return true;
  };
  const auto moved = [&](const Vec6& step) {
    const Mat3 R = times(small_turn({step[0], step[1], step[2]}), pose.R);
    return Pose{R, {pose.t[0] + step[3], pose.t[1] + step[4], pose.t[2] + step[5]}};
  };
  look(pose, looks_[here]);
  if (!usable(looks_[here])) return false;
  // While far spots still pull less, only which is the farthest is asked.
  const double settled = pulls_less < kInfinite ? kNearlySettled : kSettledErrors;
  double damped = 1e-3;
  bool near_end = false;  // the last round would have moved the head by less than its errors
  while (rounds < settings_.rounds_most) {
    ++rounds;
    const Look& now = looks_[here];
    Look& next = looks_[1 - here];
    Mat6 normal, half{};
    Vec6 toward;
    sum(now, kept, pulls_less, near_end, normal, toward);
    double left = kInfinite;  // the square of the step in its own errors
    if (halved(normal, half)) {
      const Vec6 step = solved(half, toward);
      left = 0;
      for (std::size_t a = 0; a < 6; ++a) left += step[a] * toward[a];
      if (left <= settled * settled) {
        pose = moved(step);
        return true;
      }
    }
    const double cost_now = cost(now, now, kept, pulls_less);
    for (std::size_t a = 0; a < 6; ++a) normal[a][a] *= 1 + damped;
    half = {};
    bool better = false;
    if (halved(normal, half)) {
      const Pose tried = moved(solved(half, toward));
      look(tried, next);
      if (usable(next) && cost(next, now, kept, pulls_less) <= cost_now * (1 + 1e-12)) {
        pose = tried;
        here = 1 - here;
        better = true;
      }
    }
    near_end = better && left < 1;
    damped = better ? (damped > 1e-9 ? damped / 10 : 0) : std::max(damped * 10, 1e-6);
    if (damped > 1e9) return false;
  }
  return false;
}

// ---- From starts to one head ----------------------------------------------------------------------------------------

/// The shift that brings the shape, turned as it is, nearest to the lines the spots are seen on.
bool HeadFit::place(Pose& pose) const noexcept {
  Mat3 across{};
  Vec3 toward{};
  for (std::size_t i = 0; i < count_; ++i) {
    const Spot& s = spots_[i];
    if (dot(s.along, s.along) == 0) continue;
    const Vec3 turned = times(pose.R, points_[s.point].mm);
    const Vec3 to{s.from[0] - turned[0], s.from[1] - turned[1], s.from[2] - turned[2]};
    const double along = dot(s.along, to);
    for (std::size_t a = 0; a < 3; ++a) {
      toward[a] += to[a] - s.along[a] * along;
      for (std::size_t b = 0; b < 3; ++b) across[a][b] += (a == b ? 1.0 : 0.0) - s.along[a] * s.along[b];
    }
  }
  Mat3 half{};
  if (!halved(across, half)) return false;
  pose.t = solved(half, toward);
  return true;
}

/// How many different points of the shape are kept.
std::size_t HeadFit::points(const Kept& kept) const noexcept {
  std::uint64_t points = 0;
  for (std::size_t i = 0; i < count_; ++i)
    if (kept[i]) points |= std::uint64_t{1} << spots_[i].point;
  return static_cast<std::size_t>(std::popcount(points));
}

/// Whether enough different points are kept, and not too many spots left out, of all or of any one camera's.
bool HeadFit::enough(const Kept& kept) const noexcept {
  std::array<std::size_t, kSlots> seen{}, left_out{};
  std::size_t all_out = 0;
  for (std::size_t i = 0; i < count_; ++i) {
    ++seen[spots_[i].slot];
    if (kept[i]) continue;
    ++left_out[spots_[i].slot];
    ++all_out;
  }
  for (std::size_t slot = 0; slot < kSlots; ++slot)
    if (left_out[slot] * 2 > seen[slot]) return false;
  return points(kept) >= settings_.points_least && all_out * kLeftOutOneIn <= count_;
}

/// From one start to where it leads: first with far-off spots pulling less, then by plain least squares. Either way the
/// farthest spot is left out, one at a time, until none is far off.
void HeadFit::follow(Pose pose) noexcept {
  if (end_count_ >= ends_.size()) return;
  End& end = ends_[end_count_++];
  end.kept.fill(false);
  std::fill_n(end.kept.begin(), count_, true);
  double pulls_less = kPullsLess;
  int rounds = 0;
  const Look& seen = looks_[0];
  for (;;) {
    end.settled = enough(end.kept) && settle(pose, end.kept, pulls_less, rounds);
    look(pose, looks_[0]);
    if (!end.settled) break;
    std::size_t worst = count_;
    double most = settings_.far_off;
    for (std::size_t i = 0; i < count_; ++i) {
      if (!end.kept[i]) continue;
      const double off = far(seen, i, seen.sigma[i]);
      if (off > most) {
        most = off;
        worst = i;
      }
    }
    if (worst < count_) {
      end.kept[worst] = false;
    } else if (pulls_less < kInfinite) {
      pulls_less = kInfinite;
    } else {
      break;
    }
  }
  close(end, pose, rounds);
}

/// What one start came to: where it ended, and what all spots, also those left out, say against it.
void HeadFit::close(End& end, const Pose& pose, int rounds) noexcept {
  end.pose = pose;
  end.cost = 0;
  end.left_out = 0;
  for (std::size_t i = 0; i < count_; ++i) {
    const double off = std::min(far(looks_[0], i, looks_[0].sigma[i]), settings_.far_off);
    end.cost += off * off;
    if (!end.kept[i]) ++end.left_out;
  }
  end.usable = end.settled && enough(end.kept);
  rounds_ = std::max(rounds_, rounds);
}

/// Starts from a head found, with only the spots of `kept`, and lets every spot in or out by what that says of it, until
/// the same ones stay in. It leads back to the same head, unless those kept back were all that held it there.
void HeadFit::doubt(Pose pose, const Kept& kept) noexcept {
  if (end_count_ >= ends_.size() || points(kept) < kLeastHeadPoints) return;
  End& end = ends_[end_count_++];
  end.kept = kept;
  int rounds = 0;
  for (;;) {
    end.settled = points(end.kept) >= kLeastHeadPoints && settle(pose, end.kept, kInfinite, rounds);
    look(pose, looks_[0]);
    if (!end.settled) break;
    Kept near{};
    for (std::size_t i = 0; i < count_; ++i) near[i] = far(looks_[0], i, looks_[0].sigma[i]) <= settings_.far_off;
    if (near == end.kept) break;
    end.kept = near;
  }
  close(end, pose, rounds);
}

/// Whether the face would be seen from behind, through the head: more than one in three of the spots kept lies on a side of
/// the head turned well away from its camera.
bool HeadFit::from_behind(const End& end) const noexcept {
  std::size_t behind = 0, used = 0;
  for (std::size_t i = 0; i < count_; ++i) {
    if (!end.kept[i]) continue;
    ++used;
    const Vec3 &p = points_[spots_[i].point].mm, &from = spots_[i].from;
    const Vec3 out = times(end.pose.R, Vec3{p[0], p[1], p[2] + middle_mm_}), at = times(end.pose.R, p);
    const Vec3 to{from[0] - at[0] - end.pose.t[0], from[1] - at[1] - end.pose.t[1], from[2] - at[2] - end.pose.t[2]};
    if (dot(out, to) < kTurnedAway * std::sqrt(dot(out, out) * dot(to, to))) ++behind;
  }
  return behind * kLeftOutOneIn > used;
}

/// The head that one camera would take for this one: the points kept, nearly flat as they lie, tipped the other way
/// against its line of sight.
bool HeadFit::mirrored(const Pose& pose, const Kept& kept, std::size_t slot, Pose& out) const noexcept {
  Vec3 middle{}, from{};
  double n = 0;
  bool here = false;
  for (std::size_t i = 0; i < count_; ++i) {
    if (!kept[i]) continue;
    for (std::size_t a = 0; a < 3; ++a) middle[a] += points_[spots_[i].point].mm[a];
    ++n;
    if (spots_[i].slot == slot && dot(spots_[i].along, spots_[i].along) > 0) {
      from = spots_[i].from;
      here = true;
    }
  }
  if (!here) return false;
  for (double& v : middle) v /= n;
  Mat3 spread{};
  for (std::size_t i = 0; i < count_; ++i) {
    if (!kept[i]) continue;
    const Vec3& p = points_[spots_[i].point].mm;
    for (std::size_t a = 0; a < 3; ++a)
      for (std::size_t b = 0; b < 3; ++b) spread[a][b] += (p[a] - middle[a]) * (p[b] - middle[b]);
  }
  const Vec3 flat = thinnest(spread), at = times(pose.R, middle);
  Vec3 sight{at[0] + pose.t[0] - from[0], at[1] + pose.t[1] - from[1], at[2] + pose.t[2] - from[2]};
  const double length = std::sqrt(dot(sight, sight));
  if (!(length > 0)) return false;
  for (double& v : sight) v /= length;
  out.R = times(times(mirror(sight), pose.R), mirror(flat));
  return place(out);
}

namespace {

/// A small turn w is what turn, nod and tilt do together: about y, about -x turned with the head's turn, and about the
/// head's own z. Solved for the three, each angle's share of w. False at a nod of 90 degrees, where two are one.
bool shares(const Mat3& R, std::array<Vec3, 3>& share) noexcept {
  const Vec3 of_turn{0, 1, 0};
  const double sideways = std::hypot(R[0][2], R[2][2]);  // the nod's cosine
  if (!(sideways > 0)) return false;
  const Vec3 of_nod{-R[2][2] / sideways, 0, R[0][2] / sideways};
  const Vec3 of_tilt{R[0][2], R[1][2], R[2][2]};
  const double whole = dot(of_turn, cross(of_nod, of_tilt));
  share = {cross(of_nod, of_tilt), cross(of_tilt, of_turn), cross(of_turn, of_nod)};
  for (Vec3& each : share)
    for (double& v : each) v /= whole;
  return true;
}

}  // namespace

/// From the fit's own matrix, times the misfit where that is above 1. How far a point of the shape is off weighs in the fit and is part of its
/// error, but it is the same in every set, and so not noise.
bool HeadFit::errors(const End& end, Errors& fit, Errors& noise, double& misfit) noexcept {
  Look& at = looks_[0];
  look(end.pose, at);
  Mat6 normal, half{};
  Vec6 toward;
  sum(at, end.kept, kInfinite, false, normal, toward);
  if (!halved(normal, half)) return false;

  // The spread of `toward`: each spot's own px error, and each point's shape error, which is one and the same in every
  // camera that sees the point. With each point seen once the two are `normal` again.
  Mat6 seen{}, shape{};
  for (std::size_t p = 0; p < points_.size(); ++p) {
    std::array<Vec3, 6> shared{};
    bool any = false;
    for (std::size_t i = 0; i < count_; ++i) {
      if (!end.kept[i] || spots_[i].point != p) continue;
      any = true;
      const double weight = 1 / (at.sigma[i] * at.sigma[i]);
      for (std::size_t row = 0; row < 2; ++row)
        for (std::size_t a = 0; a < 6; ++a) {
          const double pull = weight * at.by_pose[i][row][a];
          for (std::size_t j = 0; j < 3; ++j) shared[a][j] += pull * at.by[i][row][j] * points_[p].error_mm;
          for (std::size_t b = 0; b < 6; ++b)
            seen[a][b] += pull * settings_.point_px * weight * at.by_pose[i][row][b] * settings_.point_px;
        }
    }
    if (!any) continue;
    for (std::size_t a = 0; a < 6; ++a)
      for (std::size_t b = 0; b < 6; ++b) shape[a][b] += dot(shared[a], shared[b]);
  }
  misfit = std::sqrt(cost(at, at, end.kept, kInfinite) / static_cast<double>(2 * (count_ - end.left_out) - 6));

  std::array<Vec3, 3> share{};
  if (!shares(end.pose.R, share)) return false;
  for (std::size_t i = 0; i < 6; ++i) {
    Vec6 pick{};
    if (i < 3) pick[3 + i] = 1;
    else
      for (std::size_t j = 0; j < 3; ++j) pick[j] = share[i - 3][j];
    const Vec6 by = solved(half, pick);
    double from_seen = 0, from_shape = 0;
    for (std::size_t a = 0; a < 6; ++a)
      for (std::size_t b = 0; b < 6; ++b) {
        from_seen += by[a] * seen[a][b] * by[b];
        from_shape += by[a] * shape[a][b] * by[b];
      }
    const double times = std::max(1.0, misfit) * (i < 3 ? 1.0 : kDegrees);
    const double one = std::sqrt(from_seen) * times, all = std::sqrt(from_seen + std::max(0.0, from_shape)) * times;
    if (!(std::isfinite(all) && one > 0)) return false;
    (i < 3 ? noise.mm : noise.deg)[i % 3] = one;
    (i < 3 ? fit.mm : fit.deg)[i % 3] = all;
  }
  return true;
}

void HeadFit::add_fixed(const Pose& pose, Vec3& mm, Vec3& deg) const noexcept {
  std::array<Vec3, 3> share{};
  if (!shares(pose.R, share)) return;  // no head is sent there
  Vec3 by_turn = direction_deg_;  // what a turn of the frame moves the head by, mm a mm away
  for (double& v : by_turn) v /= kDegrees;
  for (std::size_t i = 0; i < 3; ++i) {
    const std::size_t j = (i + 1) % 3, k = (i + 2) % 3;
    mm[i] = std::sqrt(mm[i] * mm[i] + place_mm_[i] * place_mm_[i] + zero_mm_ * zero_mm_ + by_turn[j] * by_turn[j] * pose.t[k] * pose.t[k] +
                      by_turn[k] * by_turn[k] * pose.t[j] * pose.t[j]);
    double variance = deg[i] * deg[i];
    for (std::size_t axis = 0; axis < 3; ++axis) {
      const double frame = share[i][axis] * direction_deg_[axis];
      const double zero = (share[i][0] * pose.R[0][axis] + share[i][1] * pose.R[1][axis] + share[i][2] * pose.R[2][axis]) * zero_deg_[axis];
      variance += frame * frame + zero * zero;
    }
    deg[i] = std::sqrt(variance);
  }
}

void HeadFit::fit(std::uint64_t, std::span<const message::Keypoint> keypoints,
                  std::span<const std::uint8_t, kSlots> status, message::Head& out) noexcept {
  out = {};
  out.flags = flags_;
  rounds_ = 0;
  const auto no_head = [&out](std::uint8_t why) { out.why = why; };
  if (missing_ != 0) return no_head(missing_);
  if (keypoints.size() != keypoints_) return no_head(static_cast<std::uint8_t>(Why::model));
  std::uint8_t why = 0;
  bool any = false;
  for (std::size_t slot = 0; slot < kSlots; ++slot) {
    if (!face_[slot]) continue;
    any = any || status[slot] == static_cast<std::uint8_t>(Status::measured);
    const std::uint8_t of = why_of(status[slot]);
    if (of != 0 && (why == 0 || of < why)) why = of;
  }
  if (!any) return no_head(why != 0 ? why : static_cast<std::uint8_t>(Why::camera));
  no_head(static_cast<std::uint8_t>(Why::likelihood));  // unless a head is found

  count_ = 0;
  for (const Source& source : sources_) {
    const message::Keypoint& k = keypoints[source.keypoint];
    if (status[source.slot] != static_cast<std::uint8_t>(Status::measured) || count_ >= kMostSpots ||
        !(static_cast<double>(k.likelihood) >= settings_.likelihood_floor && std::isfinite(k.x) && std::isfinite(k.y)))
      continue;
    Spot& s = spots_[count_++];
    s = {source.slot, source.point, {k.x, k.y}, {}, {}};
    Vec3 to{};
    s.from = centers_[s.slot];
    if (calibration_->ray(s.slot, s.pixel, s.from, to))
      s.along = {to[0] - s.from[0], to[1] - s.from[1], to[2] - s.from[2]};
  }
  Kept every{};
  std::fill_n(every.begin(), count_, true);
  if (!enough(every)) return;

  end_count_ = 0;
  if (last_) follow(*last_);
  for (std::size_t i = 0; i < kTurns; ++i)
    for (std::size_t j = 0; j < kNods; ++j) {
      Pose start;
      start.R = rotation(-135.0 + 45.0 * static_cast<double>(i), j == 0 ? -30 : 30, 0);
      if (place(start)) follow(start);
    }
  const auto best_of = [this] {
    std::size_t best = end_count_;
    for (std::size_t e = 0; e < end_count_; ++e)
      if (ends_[e].usable && (best == end_count_ || ends_[e].cost < ends_[best].cost)) best = e;
    return best;
  };
  std::size_t best = best_of();
  if (best == end_count_) return;
  const End found = ends_[best];
  for (std::size_t slot = 0; slot < kSlots; ++slot) {
    Pose start;
    if (face_[slot] && mirrored(found.pose, found.kept, slot, start)) follow(start);
  }
  // What if one spot, or one camera, is wrong and holds the head where it is?
  best = best_of();
  const End doubted = ends_[best];
  for (std::size_t i = 0; i < count_; ++i) {
    Kept others = doubted.kept;
    others[i] = false;
    if (doubted.kept[i]) doubt(doubted.pose, others);
  }
  for (std::size_t slot = 0; slot < kSlots; ++slot) {
    Kept others = doubted.kept;
    for (std::size_t i = 0; i < count_; ++i) others[i] = others[i] && spots_[i].slot != slot;
    if (others != doubted.kept) doubt(doubted.pose, others);
  }

  // Every head that explains the points about as well as the best: which of them is true cannot be told. So the one sent
  // is one whose own errors reach all the others, the best such, or none.
  best = best_of();
  Errors error{}, noise{};
  Vec3 angle{};
  double misfit = 0;
  if (!errors(ends_[best], error, noise, misfit)) return;
  const double alike = settings_.far_off * std::max(1.0, misfit), most = ends_[best].cost + alike * alike;
  const auto reaches_all = [&](const End& end) {
    angle = angles(end.pose.R);
    for (std::size_t e = 0; e < end_count_; ++e) {
      if (!(ends_[e].cost <= most)) continue;
      const Vec3 other = angles(ends_[e].pose.R);
      for (std::size_t i = 0; i < 3; ++i)
        if (!(std::abs(ends_[e].pose.t[i] - end.pose.t[i]) <= kReach * error.mm[i]) ||
            !(std::abs(std::remainder(other[i] - angle[i], 360.0)) <= kReach * error.deg[i]))
          return false;
    }
    return true;
  };
  double before = -1;  // the cost of the one tried last
  while (!(errors(ends_[best], error, noise, misfit) && reaches_all(ends_[best]))) {
    before = ends_[best].cost;
    std::size_t next = end_count_;
    for (std::size_t e = 0; e < end_count_; ++e)
      if (ends_[e].usable && ends_[e].cost > before && ends_[e].cost <= most &&
          (next == end_count_ || ends_[e].cost < ends_[next].cost))
        next = e;
    if (next == end_count_) return;
    best = next;
  }
  End& end = ends_[best];
  if (!(std::abs(angle[1]) <= kMostNodDeg) || from_behind(end)) return;

  end.pose.R = straightened(end.pose.R);
  last_ = end.pose;
  out.state = static_cast<std::uint8_t>(message::State::off);  // measured
  out.why = 0;
  for (std::size_t i = 0; i < count_; ++i)
    if (end.kept[i]) out.cameras = static_cast<std::uint8_t>(out.cameras | (1u << spots_[i].slot));
  out.used = static_cast<std::uint8_t>(count_ - end.left_out);
  out.left_out = static_cast<std::uint8_t>(end.left_out);
  for (std::size_t i = 0; i < 3; ++i) {
    out.mm[i] = static_cast<float>(end.pose.t[i]);
    out.mm_fit[i] = static_cast<float>(error.mm[i]);
    out.mm_noise[i] = static_cast<float>(noise.mm[i]);
    out.deg[i] = static_cast<float>(angle[i]);
    out.deg_fit[i] = static_cast<float>(error.deg[i]);
    out.deg_noise[i] = static_cast<float>(noise.deg[i]);
  }
  add_fixed(end.pose, error.mm, error.deg);
  for (std::size_t i = 0; i < 3; ++i) {
    out.mm_error[i] = static_cast<float>(error.mm[i]);
    out.deg_error[i] = static_cast<float>(error.deg[i]);
  }
}

}  // namespace xspectator
