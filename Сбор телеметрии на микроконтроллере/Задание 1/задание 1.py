import csv
import matplotlib.pyplot as plt

times, temps, heaters, faults = [], [], [], []
with open("telemetry.csv") as f:
    for row in csv.DictReader(f):
        times.append(int(row["time_ms"]) / 1000)
        temps.append(float(row["temp_c"]))
        heaters.append(int(row["heater"]))
        faults.append(int(row["sensor_ok"]) == 0)

plt.figure(figsize=(11, 5))
plt.plot(times, temps, lw=1.4, label="temp_c (после усреднения)")
plt.axhline(40, ls="--", color="red",  label="Порог включения 40 °C")
plt.axhline(45, ls="--", color="green", label="Порог выключения 45 °C")
plt.fill_between(times, -30, 110, where=heaters, alpha=0.08, color="red")
plt.fill_between(times, -30, 110, where=faults,  alpha=0.12, color="gray")
plt.ylim(-30, 110)
plt.xlabel("Время, с"); plt.ylabel("Температура, °C")
plt.title("Термостат: температура, пороги гистерезиса и нагреватель")
plt.legend(loc="upper left", fontsize=8, ncol=2)
plt.grid(alpha=0.3)
plt.tight_layout()
plt.savefig("temp_graph.png", dpi=130)
plt.show()
