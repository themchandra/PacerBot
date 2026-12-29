#pragma once
#include <chrono>
#include <string>

class Simulation {
  using Clock = std::chrono::steady_clock;
  enum State { Idle, Ready, Running, Stopped, EmergencyStop } state = Idle;
  double targetKmh = 0, elapsedSeconds = 0, distanceMeters = 0;
  Clock::time_point last = Clock::now();

public:
  std::string handle(const std::string &line);
};
