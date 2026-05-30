# Battery Capacity Calculator

A Windows application to measure and calculate the actual capacity of your laptop battery. It tracks voltage, current, power, and accumulated capacity over time, allowing you to plot the data or review a history of past test sessions.

## Overview

This tool uses low-level Windows APIs (similar to LibreHardwareMonitor) to read real-time battery telemetry such as charge level, voltage, and charge/discharge rate. It accumulates energy (Wh) over time to calculate the true capacity of the battery during a full charge or discharge cycle.

## Features

- **Real-time Monitoring:** View live voltage, power (W), current (A), charge level (%), and battery status.
- **Charge & Discharge Modes:** Accurately measure total accumulated energy during a complete charge or discharge cycle.
- **Interactive Charts:** Visualize test results across various metrics like Voltage, Current, Power, Charge Level, and Accumulated Capacity.
- **History Viewer:** Easily manage and review previous test runs.
- **Auto-save:** Automatically stops and saves when the battery is completely charged (100% and Idle) or discharged (5%).

## Requirements

- **OS:** Windows OS (Requires Win32 API access)
- **Python:** Python 3.8+

## Installation

1. Clone this repository:
   ```bash
   git clone https://github.com/your-username/battery-capacity-calculator.git
   cd battery-capacity-calculator
   ```
2. Install the required packages:
   ```bash
   pip install -r requirements.txt
   ```

## Usage

Run the main script:

```bash
python battery_capacity_calculator.py
```

### How to Measure Battery Capacity

**Note**: The application will automatically prevent your Windows system from sleeping while a measurement is actively running. However, please **do not close your laptop lid** if it's configured to sleep or hibernate upon closing!

- **Charge Mode:**
  1. Discharge your battery down to 5%.
  2. Plug in your charger, select **Charge** mode, and click **Start**.
  3. Wait until the battery reaches 100% and the status becomes `Idle`. The application will auto-save the result.

- **Discharge Mode:**
  1. Charge your battery to 100%.
  2. Unplug your charger, select **Discharge** mode, and click **Start**.
  3. Wait until the battery drains to 5%. The application will auto-save the result.
