#pragma once

// The message that carries one heartbeat, one start of a breath or one change of why nothing is measured, and the session's
// file `body.bin` that keeps them (docs/contracts/body-message.md). wl_xspectator/bodymsg.py is the reference reading; the
// golden files in tests/golden/body-v1/ hold the two to the same bytes.
//
// `Teller` and `encode` run right after `Body`, on its thread: they allocate nothing and wait for nothing. `File` writes to
// the disk: never on that thread.

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

#include "xspectator/body.hpp"

namespace xspectator::bodymsg {

inline constexpr std::uint16_t kVersion = 1;
inline constexpr std::size_t kBytes = 80;             // a message
inline constexpr std::size_t kFileHeaderBytes = 16;   // before the header's JSON
inline constexpr std::size_t kMaxFileNameBytes = 255;
inline constexpr std::uint32_t kUnknownError = 0xFFFFFFFFu;  // lab time's error, ± ns: unknown

inline constexpr std::uint8_t kRigClock = 0x01;   // the times are on the rig's clock, which is trusted
inline constexpr std::uint8_t kByArrival = 0x02;  // the card's delay is not stated: placed by arrival
inline constexpr std::uint8_t kOneMissed = 0x04;  // the second breath in, or out, in a row

enum class Kind : std::uint8_t { beat = 1, breath_in = 2, breath_out = 3, change = 4 };  // 1 to 3 are BodyKind's

/// One message's fields, as the contract's table names them. As made here: a change to `card` with no time.
struct Message {
  Kind kind = Kind::change;
  BodySensor sensor = BodySensor::pulse;
  std::uint32_t run = 0, sequence = 0;
  std::uint64_t number = 0;
  std::int64_t time_ns = 0;
  std::int64_t found_ns = 0;  // 0 in a change
  std::int64_t next_ns = 0;   // 0 exactly when `next_error_ms` is NaN: none
  std::int64_t lab_ns = 0;    // of `time_ns`; 0 unknown
  std::uint32_t lab_error_ns = kUnknownError;
  float error_ms = std::numeric_limits<float>::quiet_NaN();  // these three: NaN in a change
  float next_error_ms = std::numeric_limits<float>::quiet_NaN();
  float period_ms = std::numeric_limits<float>::quiet_NaN();
  BodyWhy why = BodyWhy::card;
  std::uint8_t flags = 0;
};

/// Writes the message. False, and `out` is then unspecified, if it breaks a rule that a reader would refuse it for.
[[nodiscard]] bool encode(const Message& message, std::span<std::byte, kBytes> out) noexcept;
/// The message in `bytes`, if they are exactly one that keeps every rule.
std::optional<Message> decode(std::span<const std::byte> bytes) noexcept;

/// One moment on both clocks, as the newest record of the signals message has it (`mid_rig_ns`, `mid_lab_ns`,
/// `lab_error_ns`, and the header's flag). As made here: lab time is not known.
struct LabTime {
  std::int64_t program_ns = 0;
  std::int64_t lab_ns = 0;  // 0 unknown
  std::uint32_t error_ns = kUnknownError;
  bool rig_clock = false;  // the program's clock is the rig's, and trusted
};

/// Makes the messages of one `Body`, numbered in the order a reader is to have them.
class Teller {
 public:
  /// `run` is drawn at random for each `Body`; `by_arrival` when the card's file states no delay.
  Teller(BodySensor sensor, std::uint32_t run, bool by_arrival) noexcept : sensor_(sensor), run_(run), by_arrival_(by_arrival) {}

  /// `Body::why()` as it stands at `at_ns`: what is sent, and written, before anything else.
  Message state(BodyWhy why, std::int64_t at_ns, const LabTime& lab) noexcept { return change({why, at_ns}, lab); }

  /// What one `block` or `lost` of the `Body` gave, each message handed to `give` in order: a change to measured before the
  /// event that made it so, and a change that ends the measuring after the events of its millisecond.
  template <class Give>
  void tell(std::span<const BodyEvent> events, std::span<const BodyChange> changes, const LabTime& lab, Give&& give) {
    std::size_t next = 0;
    for (const BodyEvent& e : events) {
      std::size_t before = next;  // the changes up to the last one to `none` that was known when this event was found
      for (std::size_t i = next; i < changes.size(); ++i) {
        if (changes[i].why != BodyWhy::none) continue;
        if (changes[i].time_ns > e.found_ns) break;
        before = i + 1;
      }
      for (; next < before; ++next) give(change(changes[next], lab));
      give(event(e, lab));
    }
    for (; next < changes.size(); ++next) give(change(changes[next], lab));
  }

 private:
  Message event(const BodyEvent& e, const LabTime& lab) noexcept;
  Message change(const BodyChange& c, const LabTime& lab) noexcept;
  Message start(std::int64_t time_ns, const LabTime& lab) noexcept;

  BodySensor sensor_;
  std::uint32_t run_, sequence_ = 0;
  std::uint64_t changes_ = 0;
  bool by_arrival_;
};

// ---- The session's file. Not on the thread of `Body`. ----

class FileError : public std::runtime_error {
 public:
  using std::runtime_error::runtime_error;
};

/// One sensor in the file's header.
struct SensorEntry {
  BodySensor sensor{};
  std::string file;    // its file's name, without its folder
  std::string sha256;  // of that file's bytes, 64 lowercase hex digits
  BodySettings settings;
};
/// Reads the sensor's file for the header. `used` and `settings` are what the `Body` was made with. Throws FileError when the
/// file cannot be read, or no longer says `used`.
SensorEntry sensor_entry(BodySensor sensor, const std::string& path, const SensorFacts& used, const BodySettings& settings);

/// The file's first bytes; empty if the entries break a rule of the contract.
std::vector<std::byte> file_header(std::span<const SensorEntry> sensors);

/// `body.bin`, written as the messages come. One thread at a time.
class File {
 public:
  /// Makes the file and writes its header. Throws FileError: it is there already (never written over), it cannot be
  /// written, or the entries break a rule.
  File(const std::string& path, std::span<const SensorEntry> sensors);
  ~File();
  File(const File&) = delete;
  File& operator=(const File&) = delete;

  /// Adds the messages and hands them to the operating system. False when that fails or one breaks a rule: `error` says why,
  /// and from then on nothing more is written and every call says false, so that the file ends where the trouble began.
  [[nodiscard]] bool write(std::span<const Message> messages);
  /// Puts everything on the disk and closes. False if that fails, or if a `write` had failed.
  [[nodiscard]] bool close();
  /// What went wrong first; empty while nothing has.
  const std::string& error() const noexcept { return error_; }

 private:
  bool fail(const std::string& why);
  const char* refused(const Message& m) const noexcept;
  struct Seen {
    bool listed = false, any = false;
    std::uint32_t run = 0, sequence = 0;
  };
  std::string path_, error_;
  int file_ = -1;
  std::array<Seen, 2> seen_;  // the pulse's, the breath's
};

}  // namespace xspectator::bodymsg
