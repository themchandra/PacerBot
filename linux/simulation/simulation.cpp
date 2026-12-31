#include "simulation.h"
#include <cmath>
#include <nlohmann/json.hpp>
#include <set>
#include <stdexcept>
#include <vector>

using Json = nlohmann::json;

static std::string error(const char *message,
                         const char *code = "invalid_request") {
  return Json{{"ok", false}, {"error", message}, {"code", code}}.dump();
}

std::string Simulation::handle(const std::string &line) {
  // A raw NUL can make the parser accept just the prefix of a request.
  if (line.find('\0') != std::string::npos)
    return error("Unexpected null byte");

  // Check decoded names before the JSON object collapses duplicate keys.
  std::vector<std::set<std::string>> keys;
  bool duplicate = false;
  auto request = Json::parse(
      line,
      [&](int depth, Json::parse_event_t event, Json &value) {
        if (depth > 8)
          throw std::invalid_argument("Nested request");
        if (event == Json::parse_event_t::object_start)
          keys.emplace_back();
        else if (event == Json::parse_event_t::object_end)
          keys.pop_back();
        else if (event == Json::parse_event_t::key &&
                 !keys.back().insert(value.get<std::string>()).second)
          duplicate = true;
        return true;
      },
      false);
  if (duplicate)
    return error("Duplicate JSON key");
  if (!request.is_object() || !request.contains("method") ||
      !request["method"].is_string() || !request.contains("params") ||
      !request["params"].is_object() || request.size() != 2)
    return error("Expected method and params");
  auto method = request["method"].get<std::string>();
  auto &params = request["params"];
  if (method != "set_pace" && !params.empty())
    return error("Unexpected parameters");

  // Account for time at the previous speed before changing the target.
  auto now = Clock::now();
  if (state == Running) {
    auto seconds = std::chrono::duration<double>(now - last).count();
    elapsedSeconds += seconds;
    distanceMeters += seconds * targetKmh / 3.6;
  }
  last = now;

  if (method == "estop")
    state = EmergencyStop;
  else if (method == "stop") {
    if (state == Running || state == Ready)
      state = Stopped;
  } else if (method == "start" || method == "set_pace") {
    if (state == EmergencyStop)
      return error("Emergency stop latched. Restart the simulator.",
                   "conflict");
    if (method == "set_pace") {
      if (params.size() != 1 || !params.contains("pace_kmh") ||
          !params["pace_kmh"].is_number())
        return error("Expected numeric pace_kmh");
      double speed = params["pace_kmh"].get<double>();
      if (!std::isfinite(speed) || speed < 1 || speed > 30)
        return error("Expected 1–30 km/h");
      targetKmh = speed;
      if (state != Running)
        state = Ready;
    } else {
      if (!targetKmh)
        return error("Set a target pace first.", "conflict");
      state = Running;
    }
  } else if (method != "health" && method != "get_telemetry")
    return error("Unknown method");

  static constexpr const char *names[] = {"idle", "ready", "running", "stopped",
                                          "emergency_stop"};
  using namespace std::chrono;
  double speed = state == Running ? targetKmh : 0;
  Json result = {{"mode", "simulation"},
                 {"state", names[state]},
                 {"timestamp_ms", duration_cast<milliseconds>(
                                      system_clock::now().time_since_epoch())
                                      .count()},
                 {"current_speed", speed},
                 {"target_speed", targetKmh},
                 {"speed_error", speed - targetKmh},
                 {"elapsed_s", elapsedSeconds},
                 {"distance_m", distanceMeters}};
  return Json{{"ok", true}, {"result", result}}.dump();
}
