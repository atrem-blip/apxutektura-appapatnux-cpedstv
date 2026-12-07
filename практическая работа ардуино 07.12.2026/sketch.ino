const int SENSOR_PIN = A0;
const int LED_PIN    = 9;
const int BUZZER_PIN = 8;
const unsigned long INTERVAL_MS = 200;   // период опроса, мс (~5 Гц)

unsigned long lastSample = 0;

void setup() {
  Serial.begin(9600);
  pinMode(LED_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  Serial.println("time_ms,raw,voltage,sensor_ok,alarm");   // заголовок CSV
}

void loop() {
  if (millis() - lastSample >= INTERVAL_MS) {
    lastSample = millis();

    int raw = analogRead(SENSOR_PIN);
    float voltage = raw * (5.0 / 1023.0);          // 10-битный АЦП, опора 5 В

    // грубая проверка отказа: «залипание» на краях диапазона
    bool sensor_ok = (raw > 5 && raw < 1018);
    bool alarm     = sensor_ok && (voltage > 3.0);

    digitalWrite(LED_PIN, alarm ? HIGH : LOW);
    if (alarm) tone(BUZZER_PIN, 1000); else noTone(BUZZER_PIN);

    Serial.print(millis());            Serial.print(",");
    Serial.print(raw);                 Serial.print(",");
    Serial.print(voltage, 3);          Serial.print(",");
    Serial.print(sensor_ok ? 1 : 0);   Serial.print(",");
    Serial.println(alarm ? 1 : 0);
  }
}