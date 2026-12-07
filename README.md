# PacerBot

<table align="center" cellpadding="8" cellspacing="0" style="width: 100%;">
  <tr>
    <td align="center"><img src="docs/images/pacerbot_img_sep1.jpg" alt="PacerBot overview" width="100%" /></td>
    <td align="center"><img src="docs/images/IMG_2013.JPG" alt="PacerBot front view" width="100%" /></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/IMG_0824.jpg" alt="PacerBot build photo 1" width="100%" /></td>
    <td align="center"><img src="docs/images/IMG_0826.jpg" alt="PacerBot build photo 2" width="100%" /></td>
  </tr>
</table>

PacerBot is an autonomous RC vehicle designed to help runners maintain a target pace.

The project combines embedded firmware, Linux software, computer vision, real-time control, and a web-based interface to create a portable pacing system for running workouts.

## Motivation

It can be difficult for runners to hold a consistent pace during workouts.

Running watches display pace information, but runners must still repeatedly check their watch and adjust their speed.

Professional pacing systems such as WaveLight exist, but they are expensive and only available at certain tracks and events.

PacerBot was built as a lower-cost, portable pacing system that can autonomously drive around a track while maintaining a target pace.

## System Architecture

PacerBot splits processing between a BeagleY-AI and an STM32. The BeagleY-AI handles high-level control, computer vision, telemetry, and the user interface, while the STM32 handles real-time motor control and sensor acquisition.

```text
                         BeagleY-AI
┌─────────────────────────────────────────────────────┐
│                                                     │
│  React Web UI                                       │
│       ↓ HTTP                                        │
│  FastAPI Backend                                    │
│       ↓ Unix Domain Socket / JSON-RPC               │
│  RobotController (C++)                              │
│       ├── High-level robot control                  │
│       ├── Robot state management                    │
│       ├── Telemetry                                 │
│       └── UART communication                        │
│                                                     │
│  IMX219 Camera                                      │
│       ↓                                             │
│  Vision Pipeline                                    │
│       ├── Camera processing                         │
│       ├── Lane detection                            │
│       └── Autonomous steering                       │
│                                                     │
└─────────────────────────┬───────────────────────────┘
                          │ UART
                          ↓
                        STM32
                          │
              ┌───────────┼───────────┐
              │           │           │
         Motor Control   Sensors    Safety
              │
             PWM
              ↓
      ESC + Servo + Drive Motor
```

## Repository Structure

```text
linux/
  Linux host software
  - RobotController
  - UART communication
  - FastAPI backend
  - React web interface
  - Computer vision

stm32/
  STM32 firmware
  - Motor and steering control
  - PID control
  - Sensor drivers
  - Safety logic
```

ml/
  Machine learning development
  - Camera data collection
  - Dataset preparation (planned)
  - Model training and evaluation (planned)
## Hardware Used

### Core Components

- BeagleY-AI SBC
- STM32F411RE microcontroller
- IMX219 CSI camera
- 1/10 scale RC car chassis
- RC battery
- Brushed ESC
- Steering servo
- Drive motor
- IMU
- GPS receiver
- Ultrasonic distance sensor

## Development Tools

- C / C++
- Python
- React
- FastAPI
- CMake
- Ninja
- GCC / Clang
- arm-none-eabi toolchain
- STM32CubeMX
- OpenCV
- GStreamer
- Unix Domain Sockets
- Git


## Current Status

- ✅ Bidirectional UART communication between BeagleY-AI and STM32
- ✅ ESC and steering control operational
- ✅ Manual control over UART
- ✅ GPS, IMU, and ultrasonic sensor integration
- ✅ FastAPI control and telemetry API
- ✅ React web control interface
- ✅ Camera image and hardware-accelerated video capture
- 🔄 Web dashboard refinement
- 🔄 Vision pipeline development
- 🔄 Autonomous lane following

## Roadmap

- Autonomous lane detection and track following
- Closed-loop pace control
- Obstacle detection and emergency stopping
- GPS mapping and workout statistics
- Apple Watch integration

