// xspectator_calibration_replay: the C++ half of tests/test_calibration.py and tests/test_head_shape.py. It asks a
// calibration what the tests ask wl_xspectator/calibration.py, and the two must answer alike.
//
//   xspectator_calibration_replay ASKED.json ANSWERS.json
//
// ASKED: {"file": path, "rig": [{"role", "serial", "width_px", "height_px"} x 5], "project": [[slot, x, y, z], ...],
//   "ray": [[slot, x, y], ...], "triangulate": [[[slot, x, y, sigma_px], ...], ...], "meet_screen": [[from, to], ...],
//   "pairs": {"table": path of a table message, "calibrated": bool, "floor": number or null, "far_off": number or null,
//             "records": [{"status": [...], "keypoints": [[[x, y, likelihood], ...] x 5]}, ...]} (optional)}
//   "shapes": [path, ...] (optional): each is answered with what the head shape's file holds, or {"refused": key}
// ANSWERS: the id, and a list for each question, null where C++ said false; a pair's point is [x, y, z] or null. A
// calibration, table or setting that is refused exits 2 with the key on stderr's first line and the words after it.
// A null among the numbers asked is a NaN. A test tool, never in a session.

#include <fstream>
#include <iostream>
#include <cstdint>
#include <iterator>
#include <limits>
#include <optional>
#include <span>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "xspectator/calibration.hpp"
#include "xspectator/head_shape.hpp"
#include "xspectator/message.hpp"

using namespace xspectator;
using Json = nlohmann::json;

namespace {

double number(const Json& v) { return v.is_null() ? std::numeric_limits<double>::quiet_NaN() : v.get<double>(); }
Vec3 vec3(const Json& v) { return {number(v.at(0)), number(v.at(1)), number(v.at(2))}; }

Json pairs(const Json& asked, const Calibration& calibration) {
  std::ifstream in(asked.at("table").get<std::string>(), std::ios::binary);
  const std::string chars{std::istreambuf_iterator<char>(in), {}};
  const auto table = message::unpack_table(std::as_bytes(std::span(chars)));
  if (!table) throw std::runtime_error("not a table message");
  std::optional<double> floor, far_off;
  if (!asked.at("floor").is_null()) floor = asked.at("floor").get<double>();
  if (!asked.at("far_off").is_null()) far_off = asked.at("far_off").get<double>();
  const PairPoints points(asked.at("calibrated").get<bool>() ? &calibration : nullptr, *table, floor, far_off);
  message::RecordStorage storage{message::Layout(*table)};
  message::RecordView& view = storage.view();
  Json out = Json::array();
  for (const Json& record : asked.at("records")) {
    for (std::size_t slot = 0; slot < message::kSlots; ++slot) {
      view.status[slot] = record.at("status").at(slot).get<std::uint8_t>();
      for (std::size_t k = 0; k < view.keypoints[slot].size(); ++k) {
        const Json& p = record.at("keypoints").at(slot).at(k);
        view.keypoints[slot][k] = {static_cast<float>(number(p.at(0))), static_cast<float>(number(p.at(1))),
                                   static_cast<float>(number(p.at(2)))};
      }
    }
    points.step(view);
    Json said = Json::array();
    for (std::size_t p = 0; p < table->pairs.size(); ++p) {
      Json of = Json::array();
      for (const message::Point& point : view.points[p])
        of.push_back(point.x == point.x ? Json{point.x, point.y, point.z} : Json());
      said.push_back(std::move(of));
    }
    out.push_back(std::move(said));
  }
  return out;
}

Json shape(const std::string& path) {
  try {
    const Shape found = Shape::load(path);
    Json points = Json::array();
    for (const HeadPoint& p : found.points())
      points.push_back({{"name", p.name}, {"mm", p.mm}, {"error_mm", p.error_mm}});
    return {{"label", found.label()}, {"provisional", found.provisional()},
            {"zero_error_deg", found.zero_error_deg()}, {"zero_error_mm", found.zero_error_mm()}, {"points", std::move(points)}};
  } catch (const HeadShapeError& e) {
    return {{"refused", e.key()}};
  }
}

Json answers(const Json& asked) {
  RigCameras rig;
  for (std::size_t k = 0; k < rig.size(); ++k) {
    const Json& camera = asked.at("rig").at(k);
    rig[k] = {camera.at("role").get<std::string>(), camera.at("serial").get<std::string>(),
              camera.at("width_px").get<int>(), camera.at("height_px").get<int>()};
  }
  const Calibration calibration = Calibration::load(asked.at("file").get<std::string>(), rig);
  Json out{{"id", calibration.id()}, {"project", Json::array()}, {"ray", Json::array()},
           {"triangulate", Json::array()}, {"meet_screen", Json::array()}};
  for (const Json& q : asked.at("project")) {
    Vec2 pixel{};
    const bool ok = calibration.project(q.at(0).get<std::size_t>(), {number(q.at(1)), number(q.at(2)), number(q.at(3))}, pixel);
    out["project"].push_back(ok ? Json(pixel) : Json());
  }
  for (const Json& q : asked.at("ray")) {
    Vec3 from{}, to{};
    const bool ok = calibration.ray(q.at(0).get<std::size_t>(), {number(q.at(1)), number(q.at(2))}, from, to);
    out["ray"].push_back(ok ? Json(std::vector<Vec3>{from, to}) : Json());
  }
  for (const Json& q : asked.at("triangulate")) {
    std::vector<Seen> seen;
    for (const Json& s : q)
      seen.push_back({s.at(0).get<std::size_t>(), number(s.at(1)), number(s.at(2)), number(s.at(3))});
    Vec3 point{}, error{};
    const bool ok = calibration.triangulate(seen, point, error);
    out["triangulate"].push_back(ok ? Json(std::vector<Vec3>{point, error}) : Json());
  }
  for (const Json& q : asked.at("meet_screen")) {
    Vec2 mm{};
    const bool ok = calibration.meet_screen(vec3(q.at(0)), vec3(q.at(1)), mm);
    out["meet_screen"].push_back(ok ? Json(mm) : Json());
  }
  if (asked.contains("pairs")) out["pairs"] = pairs(asked.at("pairs"), calibration);
  if (asked.contains("shapes"))
    for (const Json& path : asked.at("shapes")) out["shapes"].push_back(shape(path.get<std::string>()));
  return out;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) {
    std::cerr << "xspectator_calibration_replay ASKED.json ANSWERS.json\n";
    return 1;
  }
  try {
    std::ifstream in(argv[1]);
    const Json said = answers(Json::parse(in));
    std::ofstream(argv[2]) << said.dump();
    return 0;
  } catch (const CalibrationError& e) {
    std::cerr << e.key() << "\n" << e.what() << "\n";
    return 2;
  } catch (const std::exception& e) {
    std::cerr << "xspectator_calibration_replay: " << e.what() << "\n";
    return 1;
  }
}
