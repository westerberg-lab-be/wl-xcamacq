// xspectator_replay: the C++ half of the Python tests of signals and sound (docs/contracts/signals.md, "The replay files").
// tests/signals_replay.py writes the sets, runs this, and reads what it wrote; the Python judge must say the same.
//
//   xspectator_replay --signals FILE --table FILE --rate HZ --every N,N,N,N,N --sets FILE --out FILE
//                     [--daq FILE --lag-ms MS] [--steps FILE [--lab FILE]] [--heads FILE | --head FILE]
//                     [--calibration FILE --rig FILE] [--shape FILE]
//                     [--states FILE [--usual FILE --animal ID [--day YYYY-MM-DD]]]
//
// --table is a table message (wl_xspectator.message.pack_table). With --daq, the card's data file is played by FileDaq
// into Sound, each set taking the blocks that arrived by its exposure's end plus the window and --lag-ms, and the
// features in the sets file are not read. A setting the signal file gets wrong exits 2 and names it on stderr, first
// on its own line. --every is how often each slot is due. With --steps, the page's messages are written, one a line: the table, then each step `Steps` gives,
// its three states not measured (no data). --lab holds each set's middle in lab time (i64 ns, 0 unknown), and
// --heads its head, the 104 bytes of a pulse record (not measured without it). With --head,
// HeadFit finds each set's head from its keypoints, the signal file's [head], the calibration (--rig is its rig's
// cameras, a JSON list of {"role", "serial", "width_px", "height_px"}) and the head shape, and writes it there as those
// 104 bytes. The signals and the states get that head, the calibration and the shape. What is wrong at open exits 2 with
// its key, as above. With --states
// (docs/contracts/states.md), each step carries the states after its last set, judged against --usual's file, which
// is --animal's; one that cannot be used is named on stderr and judging goes on without it. With --day, the usual is
// saved at the end with this session added, unless its file could not be used. A test tool, never in a session.
//
//   xspectator_replay --sensor FILE                          what `load_sensor` reads, as one line of JSON
//   xspectator_replay --barcode FILE --rate HZ --quiet-ms MS --out FILE
//                     `BarcodeAlive` over a file of f32 volts: a u8 for each, alive as of it or not

#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <map>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "xspectator/daq.hpp"
#include "xspectator/head_fit.hpp"
#include "xspectator/lines.hpp"
#include "xspectator/message.hpp"
#include "xspectator/sensor.hpp"
#include "xspectator/signals.hpp"
#include "xspectator/sound.hpp"
#include "xspectator/states.hpp"

using namespace xspectator;

namespace {

std::vector<std::byte> bytes_of(const std::string& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) throw std::runtime_error(path + ": cannot be read");
  std::vector<char> chars((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  const auto* bytes = reinterpret_cast<const std::byte*>(chars.data());
  return {bytes, bytes + chars.size()};  // an empty file too, whose data() may be null: memcpy may not be given that
}

template <typename T>
T take(const std::byte*& p) {
  T v;
  std::memcpy(&v, p, sizeof v);
  p += sizeof v;
  return v;
}

template <typename T>
void put(std::ofstream& out, T v) {
  out.write(reinterpret_cast<const char*>(&v), sizeof v);
}

int run(std::map<std::string, std::string>& args) {
  for (const char* need : {"--signals", "--table", "--rate", "--every", "--sets", "--out"})
    if (!args.count(need)) throw std::runtime_error(std::string("missing ") + need);
  const auto table = message::unpack_table(bytes_of(args["--table"]));
  if (!table) throw std::runtime_error(args["--table"] + ": not a table message");
  const double rate_hz = std::stod(args["--rate"]);
  const SignalSet set = load_signals(args["--signals"], *table);

  std::optional<Calibration> calibration;
  std::optional<Shape> shape;
  if (args.count("--calibration")) {
    std::ifstream in(args["--rig"]);
    const auto cameras = nlohmann::json::parse(in);
    RigCameras rig;
    for (std::size_t slot = 0; slot < rig.size(); ++slot) {
      const auto& c = cameras.at(slot);
      rig[slot] = {c.at("role").get<std::string>(), c.at("serial").get<std::string>(), c.at("width_px").get<int>(),
                   c.at("height_px").get<int>()};
    }
    calibration = Calibration::load(args["--calibration"], rig);
  }
  if (args.count("--shape")) shape = Shape::load(args["--shape"]);
  SignalsRig rig{{}, calibration ? &*calibration : nullptr, shape ? &*shape : nullptr};
  std::istringstream every(args["--every"]);
  for (auto& e : rig.every) {
    std::string one;
    std::getline(every, one, ',');
    e = static_cast<std::uint32_t>(std::stoul(one));
  }
  std::optional<HeadFit> head_fit;
  std::ofstream found_heads;
  if (args.count("--head")) {
    head_fit.emplace(rig.calibration, rig.shape, set.head, *table);
    found_heads.open(args["--head"], std::ios::binary);
  }
  Signals signals(set, rate_hz, rig);

  std::optional<States> judge;
  bool usual_ok = true;
  if (args.count("--states")) {
    const StateSet states_set = load_states(args["--states"], *table, set);
    Usual usual;
    try {
      if (args.count("--usual")) usual = load_usual(args["--usual"], states_set, args["--animal"]);
    } catch (const UsualError& e) {
      std::cerr << e.what() << "\n";
      usual_ok = false;
    }
    judge.emplace(states_set, std::move(usual), rate_hz, rig);
  }

  std::optional<daq::FileDaq> card;
  std::optional<Sound> sound;
  std::int64_t lag_ns = 0;
  if (args.count("--daq")) {
    card.emplace(args["--daq"]);
    card->open();
    card->arm();
    try {
      sound.emplace(card->facts(), set.sound);
    } catch (const std::invalid_argument& e) {
      std::cerr << e.what() << "\n";
      return 2;
    }
    lag_ns = daq::ns_of_ms(std::stod(args.count("--lag-ms") ? args["--lag-ms"] : "0"));
  }

  const std::size_t keypoints = set.keypoints, features = set.features, count = set.rules.size();
  const std::size_t record = 8 + 8 + 8 + message::kSlots + 12 * keypoints + 4 * features;
  const auto sets = bytes_of(args["--sets"]);
  if (sets.size() % record != 0) throw std::runtime_error("the sets file is not whole records");
  std::ofstream out(args["--out"], std::ios::binary);
  std::vector<message::Keypoint> k(keypoints);
  std::vector<float> f(features);
  std::vector<message::SignalState> states(count);
  Lines lines(set);
  Steps steps(set, std::int64_t{page::kStepMs} * 1'000'000, table->head);
  std::vector<Line> drawn(count);
  const auto page_table = page::page_table(set, *table, 1);
  const std::uint32_t page_id = page::table_id(page_table);
  std::ofstream messages;
  std::vector<std::byte> lab, heads;
  if (args.count("--steps")) {
    messages.open(args["--steps"], std::ios::binary);
    const std::string packed = page::pack(page_table);
    if (packed.empty()) throw std::runtime_error("the page's table breaks a rule");
    messages << packed << '\n';
  }
  if (args.count("--lab")) {
    lab = bytes_of(args["--lab"]);
    if (lab.size() != sets.size() / record * 8) throw std::runtime_error("the lab file is not one time a set");
  }
  static_assert(sizeof(message::Head) == 104);
  if (args.count("--heads")) {
    heads = bytes_of(args["--heads"]);
    if (heads.size() != sets.size() / record * sizeof(message::Head))
      throw std::runtime_error("the heads file is not one head a set");
  }
  std::optional<daq::Block> pending;
  bool card_over = false;
  const std::int64_t window_ns = daq::ns_of_ms(set.sound.window_ms);
  for (std::size_t at = 0; at < sets.size(); at += record) {
    const std::byte* p = sets.data() + at;
    const auto number = take<std::uint64_t>(p);
    const auto start = take<std::int64_t>(p), end = take<std::int64_t>(p);
    std::array<std::uint8_t, message::kSlots> status{};
    for (auto& s : status) s = take<std::uint8_t>(p);
    for (auto& kp : k) kp = {take<float>(p), take<float>(p), take<float>(p)};
    for (auto& v : f) v = take<float>(p);
    bool by_arrival = false;
    if (sound) {
      const std::int64_t horizon = end + window_ns + lag_ns;
      while (!card_over) {
        if (!pending) {
          const daq::Next next = card->next(std::chrono::nanoseconds(0));
          if (const auto* b = std::get_if<daq::Block>(&next)) pending = *b;
          else card_over = true;
        }
        if (!pending || pending->arrived_ns > horizon) break;
        sound->block(*pending);
        pending.reset();
      }
      std::vector<float> computed(kFeatures);
      by_arrival = sound->features(number, start, end, computed);
      for (std::size_t i = 0; i < features; ++i) {
        f[i] = std::numeric_limits<float>::quiet_NaN();
        for (std::size_t j = 0; j < kFeatures; ++j)
          if (table->sound[i] == kFeatureNames[j]) f[i] = computed[j];
      }
    }
    message::RecordView view;
    view.set = number;
    view.mid_rig_ns = start + (end - start) / 2;
    if (!lab.empty()) std::memcpy(&view.mid_lab_ns, lab.data() + at / record * 8, 8);
    if (!heads.empty()) std::memcpy(&view.head, heads.data() + at / record * sizeof view.head, sizeof view.head);
    if (head_fit) {
      head_fit->fit(number, k, std::span<const std::uint8_t, message::kSlots>(status), view.head);
      const message::Head& h = view.head;
      for (const std::uint8_t v : {h.state, h.why, h.flags, h.cameras, h.used, h.left_out, std::uint8_t{0}, std::uint8_t{0}})
        put(found_heads, v);
      for (const auto* numbers : {&h.mm, &h.mm_error, &h.mm_fit, &h.mm_noise, &h.deg, &h.deg_error, &h.deg_fit, &h.deg_noise})
        for (const float v : *numbers) put(found_heads, v);
    }
    signals.step(number, k, std::span<const std::uint8_t, message::kSlots>(status), view.head, f, states);
    view.status = status;
    for (std::size_t slot = 0, from = 0; slot < message::kSlots; ++slot) {
      const std::size_t n = table->cameras[slot].keypoints.size();
      view.keypoints[slot] = std::span(k).subspan(from, n);
      from += n;
    }
    view.signals = states;
    view.sound = f;
    if (messages.is_open()) {
      lines.step(k, std::span<const std::uint8_t, message::kSlots>(status), f, drawn);
      if (auto step = steps.add(view, drawn)) {
        step->run = page_table.run;
        step->table_id = page_id;
        if (judge)  // as the step's last set left them: this set is the next step's
          step->states.assign(judge->now().begin(), judge->now().end());
        else
          step->states.assign(page::kStates.size(), {static_cast<std::uint8_t>(message::State::not_measured),
                                                    page::kWhyNoData, 0, {}});
        const std::string packed = page::pack(*step);
        if (packed.empty()) throw std::runtime_error("a step breaks a rule of the page message");
        messages << packed << '\n';
      }
    }
    if (judge) judge->step(view);
    for (float v : f) put(out, v);
    put<std::uint8_t>(out, by_arrival ? 1 : 0);
    for (const auto& s : states) {
      put(out, s.state);
      put(out, s.why);
      put(out, s.changes);
    }
  }
  if (judge && usual_ok && args.count("--usual") && args.count("--day"))
    save_usual(args["--usual"], judge->close(args["--day"]), args["--animal"]);
  return 0;
}

int say_sensor(const std::string& path) {
  const SensorFacts f = load_sensor(path);
  const auto or_null = [](const std::optional<double>& v) { return v ? nlohmann::json(*v) : nlohmann::json(nullptr); };
  std::cout << nlohmann::json{{"name", f.name},
                              {"gain", f.gain},
                              {"zeros_hz", f.zeros_hz},
                              {"poles_hz", f.poles_hz},
                              {"pole_pairs_hz", f.pole_pairs_hz},
                              {"delay_ms", f.delay_ms},
                              {"delay_error_ms", f.delay_error_ms},
                              {"delay_out_ms", or_null(f.delay_out_ms)},
                              {"delay_out_error_ms", or_null(f.delay_out_error_ms)},
                              {"band_low_hz", f.band_low_hz},
                              {"band_high_hz", f.band_high_hz},
                              {"volts_low", f.volts_low},
                              {"volts_high", f.volts_high}}
                   .dump()
            << "\n";
  return 0;
}

int say_barcode(std::map<std::string, std::string>& args) {
  const std::vector<std::byte> bytes = bytes_of(args["--barcode"]);
  BarcodeAlive code(std::stod(args["--rate"]), std::stod(args["--quiet-ms"]));
  std::ofstream out(args["--out"], std::ios::binary);
  const std::byte* p = bytes.data();
  for (std::size_t i = 0; i < bytes.size() / sizeof(float); ++i) {
    const auto v = take<float>(p);
    code.block({&v, 1});
    out.put(code.alive() ? 1 : 0);
  }
  return out ? 0 : 1;
}

int refused(const auto& e) {
  std::cerr << e.key() << "\n" << e.what() << "\n";
  return 2;
}

}  // namespace

int main(int argc, char** argv) {
  std::map<std::string, std::string> args;
  for (int i = 1; i + 1 < argc; i += 2) args[argv[i]] = argv[i + 1];
  try {
    if (args.count("--sensor")) return say_sensor(args["--sensor"]);
    if (args.count("--barcode")) return say_barcode(args);
    return run(args);
  } catch (const SignalsError& e) {
    return refused(e);
  } catch (const StatesError& e) {
    return refused(e);
  } catch (const CalibrationError& e) {
    return refused(e);
  } catch (const HeadShapeError& e) {
    return refused(e);
  } catch (const HeadFitError& e) {
    return refused(e);
  } catch (const SensorError& e) {
    return refused(e);
  } catch (const std::exception& e) {
    std::cerr << "xspectator_replay: " << e.what() << "\n";
    return 1;
  }
}
