#pragma once

// The acquisition card in the camera PC: the sync box's buffered copies of MIC, MIC2 and ACC, BARCODE_RAW (design
// §3.4), and, where the card has them, PULSE and BREATH (docs/contracts/beats-and-breaths.md), as blocks of samples
// (docs/contracts/signals.md, "The acquisition card").
//
// `Daq` is shaped as wl-xeyes' camera interface is: open, arm, next..., stop; and open again to start over. Its own
// `Next` and `Faults` live here (preflight F15) until the shared layer has them. No card is chosen: every number of
// one comes from its file, `daq/<model>.toml`.

#include <array>
#include <bit>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

namespace xspectator::daq {

static_assert(std::endian::native == std::endian::little, "the card's file is read as it lies: little-endian floats");

/// The channels, in this order everywhere a channel is numbered. MIC is the left microphone and MIC2 the right (the
/// design's §3.4 names them in that order). Every card has the first `kAlways`; a card has either, both or neither of
/// the others.
inline constexpr std::size_t kChannels = 6, kAlways = 4;
enum class Channel : std::uint8_t { mic = 0, mic2 = 1, acc = 2, barcode_raw = 3, pulse = 4, breath = 5 };
inline constexpr std::array<std::string_view, kChannels> kChannelNames = {"MIC", "MIC2", "ACC", "BARCODE_RAW",
                                                                          "PULSE", "BREATH"};
/// A grounded input in the card's list, read before the pulse so that nothing leaks into it. No channel: used by nothing.
inline constexpr std::string_view kGroundName = "GROUND";
/// What the sync box sends on PULSE and BREATH for "not measured": the range of a card with either reaches below it.
inline constexpr double kNotMeasuredV = -5.0;

/// A card's file or a card's data file that cannot be used, or a card that cannot run. `key` names what was wrong.
class DaqError : public std::runtime_error {
 public:
  explicit DaqError(const std::string& what, std::string key = {}) : std::runtime_error(what), key_(std::move(key)) {}
  const std::string& key() const noexcept { return key_; }

 private:
  std::string key_;
};

/// What a card's file says (`daq/<model>.toml`). Nothing in it defaults but `delay_ms`, which is absent until measured.
struct DaqFacts {
  std::string name;
  double rate_hz = 0;                     ///< samples a second, each channel
  double volts_min = 0, volts_max = 0;    ///< the range it is set to
  /// Where channel c lies in each frame of samples, column[c]; none for one the card does not have. The order of the
  /// frame is the order of reading.
  std::array<std::optional<std::uint8_t>, kChannels> column{};
  std::optional<std::uint8_t> ground;  ///< where the grounded input lies, if the card has one
  /// From a block's last sample to its arrival here, ms. Absent until measured: sound is then placed by arrival alone.
  std::optional<double> delay_ms;

  /// The floats in a frame: the channels the card has, and its grounded input.
  std::size_t width() const noexcept;
  /// How long after its frame's first input channel `c` is read, by its place in the list, the inputs spread evenly over
  /// the frame (ASSUMED); none for a channel the card does not have. No placed time holds it: every channel of a frame is
  /// placed at the frame's one time (docs/contracts/signals.md, "Placing samples in time").
  std::optional<std::int64_t> offset_ns(Channel c) const noexcept;
  bool operator==(const DaqFacts&) const = default;
};

/// Reads `daq/<model>.toml`. Throws DaqError naming the file and the key that is missing, unknown or wrong.
DaqFacts load_daq(const std::string& path);

/// One block of samples. `samples` are the card's memory: good until the next call of `next` or `stop`.
struct Block {
  std::uint64_t index = 0;         ///< its number since `arm`; one that never came leaves its number out
  std::uint64_t first_sample = 0;  ///< its first frame's number since `arm`
  std::int64_t arrived_ns = 0;     ///< when it arrived here, on the program's clock
  std::uint32_t frames = 0;
  std::span<const float> samples;  ///< frames x `DaqFacts::width()` volts, each frame laid out by `DaqFacts::column`
};
/// No block in the time given. Ask again.
struct Waited {};
/// The card is gone, and nobody asked it to go.
struct Lost {
  std::string_view why;
};
/// No more blocks: the end of the file, or `stop`.
struct Ended {
  std::string_view why;
};
using Next = std::variant<Block, Waited, Lost, Ended>;

/// What goes wrong, and when. Left out, nothing does.
struct Faults {
  std::uint64_t drop_every = 0;             ///< the last block of every so many never comes; 2 or more, 0 none
  std::optional<std::uint64_t> die_at;      ///< the block whose place `Lost` takes, for good
  std::optional<std::uint64_t> freeze_at;   ///< the first of the blocks that never come, with no word: `Waited`
  bool drops(std::uint64_t block) const noexcept { return drop_every >= 2 && (block + 1) % drop_every == 0; }
};

/// open, arm, next..., stop; and open again to start over. One thread at a time.
class Daq {
 public:
  virtual ~Daq() = default;
  Daq(const Daq&) = delete;
  Daq& operator=(const Daq&) = delete;

  const DaqFacts& facts() const noexcept { return facts_; }

  /// Everything that can fail or takes memory. Throws DaqError.
  void open();
  /// Blocks start now. Throws DaqError unless open. From here on nothing allocates or throws.
  void arm();
  /// The next block, waiting for it no longer than `wait`. After `Lost` or `Ended`, the same again.
  Next next(std::chrono::nanoseconds wait) noexcept;
  /// Always allowed. `next` says `Ended` after it.
  void stop() noexcept;

 protected:
  explicit Daq(DaqFacts facts);
  DaqFacts facts_;

 private:
  enum class State { closed, open, armed };
  virtual void do_open() = 0;
  virtual void do_arm() = 0;
  virtual Next do_next(std::chrono::nanoseconds wait) noexcept = 0;
  virtual void do_stop() noexcept = 0;

  State state_ = State::closed;
  bool over_now_ = false;                  // it said Lost or Ended since `arm`
  Next over_ = Ended{"ended: not armed"};  // what `next` says while there is nothing to ask for
};

/// Goes round and round `blocks`, drawn beforehand, each `frames x width` floats. Every block comes at once, in order:
/// block k's first sample is the frames before it, sample j is taken at j / rate_hz s after `arm` (0 ns), and a block
/// arrives at its last sample's time plus the file's `delay_ms` where stated.
class SimDaq final : public Daq {
 public:
  SimDaq(DaqFacts facts, std::vector<std::vector<float>> blocks, Faults faults = {});

 private:
  void do_open() override {}
  void do_arm() override;
  Next do_next(std::chrono::nanoseconds wait) noexcept override;
  void do_stop() noexcept override {}

  const std::vector<std::vector<float>> blocks_;
  const Faults faults_;
  std::uint64_t block_ = 0;   // the next one's number
  std::uint64_t sample_ = 0;  // its first sample's
};

/// Plays a card's data file (docs/contracts/signals.md, "The card's data file"): its facts are the file's, read when it
/// is made; its blocks are read one at a time, each when asked, into memory made at `open`.
class FileDaq final : public Daq {
 public:
  /// Throws DaqError naming the file and what is wrong with its header or its length.
  explicit FileDaq(std::string path);
  ~FileDaq() override;

  std::uint32_t block_frames() const noexcept { return block_frames_; }
  std::uint64_t frames() const noexcept { return frames_; }

 private:
  void do_open() override;
  void do_arm() override;
  Next do_next(std::chrono::nanoseconds wait) noexcept override;
  void do_stop() noexcept override;

  const std::string path_;
  std::uint32_t block_frames_ = 0;
  std::uint64_t frames_ = 0, body_offset_ = 0;
  std::int64_t start_ns_ = 0, lag_ns_ = 0;
  std::vector<float> buffer_;
  int fd_ = -1;
  std::uint64_t block_ = 0;
};

/// The time of sample `j`, `ns` after sample 0: floor(j x 1e9 / rate_hz), as the contract writes it.
std::int64_t sample_ns(std::uint64_t j, double rate_hz) noexcept;
/// ms to whole ns: floor(ms x 1e6 + 0.5).
std::int64_t ns_of_ms(double ms) noexcept;

}  // namespace xspectator::daq
