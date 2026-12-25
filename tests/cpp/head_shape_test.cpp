// The head shape's file in C++ (include/xspectator/head_shape.hpp). tests/test_head_shape.py holds both readings to each
// other over many broken files, through tests/cpp/calibration_replay.cpp.

#include <gtest/gtest.h>

#include <filesystem>
#include <fstream>
#include <functional>
#include <random>
#include <string>

#include <nlohmann/json.hpp>

#include "xspectator/head_shape.hpp"

using namespace xspectator;
using Json = nlohmann::json;

namespace {

const std::string kShape = XSPECTATOR_TESTS "/fixtures/head/shape.json";

std::string refused_by(const std::function<void(Json&)>& change) {
  std::ifstream in(kShape);
  Json document = Json::parse(in);
  change(document);
  const auto path = std::filesystem::temp_directory_path() / ("xspectator-shape-" + std::to_string(std::random_device{}()));
  std::ofstream(path) << document.dump();
  std::string key = "nothing";
  try {
    Shape::load(path.string());
  } catch (const HeadShapeError& e) {
    key = e.key();
  }
  std::filesystem::remove(path);
  return key;
}

}  // namespace

TEST(HeadShape, TheFixtureIsRead) {
  const Shape shape = Shape::load(kShape);
  EXPECT_EQ(shape.label(), "invented@1");
  EXPECT_FALSE(shape.provisional());
  EXPECT_NEAR(shape.zero_error_deg()[1], 1.005, 0.001);  // the nod's: 1 mm at each place, over 57 mm
  ASSERT_EQ(shape.points().size(), 11u);
  EXPECT_EQ(shape.points().at(8).name, "ear_l");
  EXPECT_EQ(shape.points().at(8).mm, (Vec3{47, 6, -50}));  // the animal's left is x above 0; behind the eyes, z below 0
  EXPECT_EQ(shape.points().at(8).error_mm, 2.0);
}

TEST(HeadShape, OneNobodyAcceptedIsRefused) {
  EXPECT_EQ(refused_by([](Json&) {}), "nothing");
  EXPECT_EQ(refused_by([](Json& d) { d["accepted_by_person"] = false; }), "accepted_by_person");
  EXPECT_EQ(refused_by([](Json& d) { d.erase("accepted_by_person"); }), "accepted_by_person");
}

TEST(HeadShape, WhatMovesOnTheFaceIsRefused) {
  for (const char* name : {"mouth_l", "chin", "tongue", "lid_r"})
    EXPECT_EQ(refused_by([&](Json& d) { d["points"][3]["name"] = name; }), "points[3].name") << name;
}

TEST(HeadShape, AFlatHeadIsRefused) {
  EXPECT_EQ(refused_by([](Json& d) {
              for (Json& p : d["points"]) p["mm"][2] = 1.9;
            }),
            "points");
}
