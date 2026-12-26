#pragma once

// The signals message, byte by byte (docs/contracts/signals-message.md). wl_xspectator/message.py is the reference
// reading; the golden files in tests/golden/message-v2/ hold the two to the same bytes.
//
// What runs per set, `pack_pulses`, allocates nothing and takes nothing that another thread holds. A table is turned
// into a `Layout` once, when the program opens or the table changes, and the records' storage is made then.

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <span>
#include <string>
#include <vector>

namespace xspectator::message {

inline constexpr std::uint16_t kVersion = 2;
inline constexpr std::size_t kHeaderBytes = 32;
inline constexpr std::size_t kMaxBytes = 8192;
inline constexpr std::size_t kMaxTableBytes = kMaxBytes - kHeaderBytes;  // 8160
inline constexpr std::size_t kRecordFixedBytes = 148;

inline constexpr std::size_t kSlots = 5;
inline constexpr std::size_t kMaxKeypoints = 36;  // a camera's
inline constexpr std::size_t kMaxPairs = 2;
inline constexpr std::size_t kMaxPoints = 48;  // a pair's
inline constexpr std::size_t kMaxSignals = 64;
inline constexpr std::size_t kMaxSound = 32;
inline constexpr std::size_t kMaxNameBytes = 16;  // UTF-8 bytes of a keypoint, point, signal, feature, pair, role or calibration
inline constexpr std::size_t kMaxModelBytes = 64;  // a model's and a head shape's, "<name>@<version>"

inline constexpr std::uint32_t kUnknownError = 0xFFFFFFFFu;  // an error of ± this many ns: unknown
inline constexpr std::uint16_t kSkippedMax = 0xFFFFu;        // `skipped` stops here

inline constexpr std::uint16_t kRigClock = 0x0001;       // header flag bit 0: on the rig's clock, which is trusted
inline constexpr std::uint8_t kArrivalTime = 0x01;       // record flag bit 0: the time is the arrival time
inline constexpr std::uint8_t kSoundByArrival = 0x02;    // record flag bit 1: sound placed by arrival
inline constexpr std::uint8_t kHeadProvisional = 0x01;   // head flag bit 0: the head shape is provisional

enum class Kind : std::uint8_t { table = 1, pulses = 2 };
enum class State : std::uint8_t { off = 0, on = 1, not_measured = 2 };
enum class Why : std::uint8_t {
  none = 0, camera = 1, lamp = 2, model = 3, sound_input = 4, not_calibrated = 5, not_set = 6, likelihood = 7,
  blocked = 10, too_rough = 11  // 8 (no data) and 9 (learning) are the page message's own, and are refused here
};
/// not_due: this camera takes no picture in this set, as the rig is set. blocked: something of the rig stands in its
/// view. With no_frame, camera_lost, not_due and blocked, the slot's `present` bit is 0.
enum class Status : std::uint8_t {
  measured = 0, no_frame = 1, camera_lost = 2, lamp_wrong = 3, no_model = 4, not_due = 5, blocked = 6
};

struct CameraEntry {
  std::uint8_t slot = 0;
  std::string role;
  std::string model;  // "<name>@<version>" from the model's folder; "" with no model loaded
  std::vector<std::string> keypoints;
  bool operator==(const CameraEntry&) const = default;
};

struct PairEntry {
  std::string name;
  std::array<std::uint8_t, 2> slots{};
  std::vector<std::string> points;
  bool operator==(const PairEntry&) const = default;
};

struct HeadEntry {
  std::string shape;        // "<name>@<version>" of the animal's head shape; "" with none
  std::string calibration;  // the id of the cameras' calibration; "" with none
  bool operator==(const HeadEntry&) const = default;
};

struct Table {
  std::array<CameraEntry, kSlots> cameras;  // slot k at index k
  std::vector<PairEntry> pairs;
  std::vector<std::string> signals;
  std::vector<std::string> sound;
  HeadEntry head;
  bool operator==(const Table&) const = default;
};

struct Header {
  Kind kind = Kind::pulses;
  std::uint8_t records = 0;  // set by the packers; read by `unpack_header`
  std::uint32_t run = 0;
  std::uint32_t table_id = 0;
  std::int64_t sent_ns = 0;
  std::uint16_t rate_hz = 0;
  std::uint16_t flags = 0;
  std::uint32_t bytes = 0;  // after the header; set by the packers
};

struct SignalState {
  std::uint8_t state, why;  // State, Why: why is not 0 exactly when the state is "not measured"
  std::uint16_t changes;
};

struct Keypoint {
  float x, y, likelihood;  // full-sensor pixels, x right, y down; NaN, NaN, 0 in a slot not measured
};

struct Point {
  float x, y, z;  // mm; all NaN where not calibrated or not seen by both cameras
};

inline constexpr std::array<float, 3> kNoNumbers{std::numeric_limits<float>::quiet_NaN(),
                                                  std::numeric_limits<float>::quiet_NaN(),
                                                  std::numeric_limits<float>::quiet_NaN()};

/// The head's place and direction in one set (the contract's "The head": frame, units and signs). As made here: not
/// measured, for no calibration, with no number.
struct Head {
  std::uint8_t state = 2;     // 0 measured, 2 not measured
  std::uint8_t why = 5;       // Why; 0 exactly when measured
  std::uint8_t flags = 0;     // kHeadProvisional
  std::uint8_t cameras = 0;   // bit k: slot k's points were used
  std::uint8_t used = 0;      // points, all cameras together
  std::uint8_t left_out = 0;  // points left out as far off the fit
  std::array<float, 3> mm = kNoNumbers;         // x, y, z
  std::array<float, 3> mm_error = kNoNumbers;   // the total error, one standard deviation
  std::array<float, 3> mm_fit = kNoNumbers;     // the part of it that differs between heads on other points
  std::array<float, 3> mm_noise = kNoNumbers;   // the part of that that is new in each set
  std::array<float, 3> deg = kNoNumbers;        // turn, nod, tilt
  std::array<float, 3> deg_error = kNoNumbers;  // total, fit's and noise, as of the place
  std::array<float, 3> deg_fit = kNoNumbers;
  std::array<float, 3> deg_noise = kNoNumbers;
};

/// One record. Its spans point into storage the caller made at open (`RecordStorage`), sized by the `Layout`.
struct RecordView {
  std::uint64_t set = 0;
  std::int64_t mid_rig_ns = 0;
  std::uint32_t rig_error_ns = kUnknownError;
  std::uint32_t lab_error_ns = kUnknownError;
  std::int64_t mid_lab_ns = 0;
  std::uint16_t skipped = 0;
  std::uint8_t flags = 0;
  std::uint8_t present = 0;
  std::array<std::uint8_t, kSlots> status{};
  std::array<std::span<Keypoint>, kSlots> keypoints;  // K of slot k each
  std::array<std::span<Point>, kMaxPairs> points;     // P of pair p each; empty past the table's pairs
  std::span<SignalState> signals;
  std::span<float> sound;
  Head head;
};

/// The table's canonical JSON (the contract's "The table"); empty if the table breaks a rule of the contract.
std::string table_json(const Table& table);

/// CRC-32 of `table_json(table)`, 1 where that is 0; 0 if the table breaks a rule (0 is never an id).
std::uint32_t table_id(const Table& table);

/// Where each part of a record lies under one table. Made at open; throws std::invalid_argument if the table breaks
/// a rule of the contract.
class Layout {
 public:
  explicit Layout(const Table& table);
  std::size_t record_bytes() const noexcept { return record_bytes_; }
  std::uint32_t table_id() const noexcept { return table_id_; }
  std::size_t keypoints(std::size_t slot) const noexcept { return keypoints_[slot]; }
  std::size_t pairs() const noexcept { return pairs_; }
  std::size_t points(std::size_t pair) const noexcept { return points_[pair]; }
  std::size_t signals() const noexcept { return signals_; }
  std::size_t sound() const noexcept { return sound_; }
  /// Whether the table names a head shape and a calibration: without both, no head is measured.
  bool head() const noexcept { return head_; }

 private:
  std::size_t record_bytes_ = 0;
  std::uint32_t table_id_ = 0;
  std::array<std::size_t, kSlots> keypoints_{};
  std::size_t pairs_ = 0;
  std::array<std::size_t, kMaxPairs> points_{};
  std::size_t signals_ = 0;
  std::size_t sound_ = 0;
  bool head_ = false;
};

/// The storage for one record under a layout, made at open, and a view of it.
class RecordStorage {
 public:
  explicit RecordStorage(const Layout& layout);
  RecordStorage(const RecordStorage&) = delete;
  RecordStorage& operator=(const RecordStorage&) = delete;
  RecordView& view() noexcept { return view_; }
  const RecordView& view() const noexcept { return view_; }

 private:
  std::vector<Keypoint> keypoints_;
  std::vector<Point> points_;
  std::vector<SignalState> signals_;
  std::vector<float> sound_;
  RecordView view_;
};

/// Packs one or two records, newest first, into `out`. The header's kind must be pulses and its table id the
/// layout's; `records` and `bytes` are written here. Returns the message's length, or 0 if it does not fit in `out`
/// or anything breaks a rule a reader would refuse. Allocates nothing.
std::size_t pack_pulses(const Layout& layout, const Header& header, std::span<const RecordView> newest_first,
                        std::span<std::byte> out) noexcept;

/// A table message. The header's kind must be table and its table id the table's. Empty if anything breaks a rule.
/// At open only: it allocates.
std::vector<std::byte> pack_table(const Header& header, const Table& table);

/// The header, if the message's header keeps every rule: magic, version, kind, records for the kind, a table id not 0,
/// no unknown flag, a byte count equal to the length after it, and at most 8192 bytes in all.
std::optional<Header> unpack_header(std::span<const std::byte> message) noexcept;

/// The table a table message carries, if the message keeps every rule: its JSON in canonical form, within the
/// limits, and its id the CRC of its bytes. Allocates.
std::optional<Table> unpack_table(std::span<const std::byte> message) noexcept;

/// Reads record `k` of a pulses message laid out by `layout` into `out`, whose spans must be the layout's sizes.
/// False if the message breaks a rule, names another table, or has no record `k`; `out` is then unspecified.
/// Allocates nothing.
bool unpack_record(const Layout& layout, std::span<const std::byte> message, std::size_t k, RecordView& out) noexcept;

}  // namespace xspectator::message
