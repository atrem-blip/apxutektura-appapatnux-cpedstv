// Термостат с калибровкой и защитой от обрыва — Arduino Uno (Wokwi)
const int   N       = 8;       // окно скользящего среднего
const float T_ON    = 40.0;    // порог включения нагревателя, °C
const float T_OFF   = 45.0;    // порог выключения, °C
const int   PIN_LED = 9;
const int   PIN_BUZ = 8;

int   buf[N];
int   idx = 0;
long  sum = 0;

bool  heater = false;
unsigned long last = 0;

float calibrate(float avgRaw) {
  float v = avgRaw * 5.0 / 1023.0;
  // две реперные точки: (1,0 В → 0 °C), (4,0 В → 100 °C)
  return 0.0 + (v - 1.0) * (100.0 - 0.0) / (4.0 - 1.0);
}

void setup() {
  Serial.begin(9600);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZ, OUTPUT);
  for (int i = 0; i < N; i++) buf[i] = 0;   // буфер начинается с нулей
  Serial.println("time_ms,raw,voltage,temp_c,heater,sensor_ok");  // заголовок CSV
}

void loop() {
  if (millis() - last < 250) return;        // ровно 4 опроса в секунду
  last = millis();

  int raw = analogRead(A0);
  sum -= buf[idx];  buf[idx] = raw;  sum += raw;  idx = (idx + 1) % N;
  float avgRaw = sum / (float)N;

  bool  ok = (raw > 5 && raw < 1018);
  float t  = calibrate(avgRaw);

  if (ok) {
    if (t < T_ON)       heater = true;      // включаем ниже 40
    else if (t > T_OFF) heater = false;     // выключаем выше 45
    // между 40 и 45 состояние не меняется — это и есть гистерезис
  } else {
    heater = false;                         // защита: отказ датчика -> нагрев выключен
  }

  digitalWrite(PIN_LED, heater ? HIGH : LOW);
  if (heater) tone(PIN_BUZ, 1000); else noTone(PIN_BUZ);

  Serial.print(millis());                 Serial.print(",");
  Serial.print(raw);                      Serial.print(",");
  Serial.print(avgRaw * 5.0 / 1023.0, 3); Serial.print(",");
  Serial.print(t, 2);                     Serial.print(",");
  Serial.print(heater ? 1 : 0);           Serial.print(",");
  Serial.println(ok ? 1 : 0);
}

