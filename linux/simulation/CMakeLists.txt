cmake_minimum_required(VERSION 3.18)
project(PacerBotSimulation LANGUAGES CXX)

# Deliberately separate from pacerBot, HAL and comm_uart.
find_path(JSON_INCLUDE nlohmann/json.hpp REQUIRED)
add_executable(pacerbot_sim main.cpp simulation.cpp ../app/src/controller_server.cpp)
target_compile_features(pacerbot_sim PRIVATE cxx_std_17)
target_include_directories(pacerbot_sim PRIVATE ../app/include)
target_include_directories(pacerbot_sim SYSTEM PRIVATE ${JSON_INCLUDE})
target_compile_options(pacerbot_sim PRIVATE -Wall -Wextra -Wpedantic)
