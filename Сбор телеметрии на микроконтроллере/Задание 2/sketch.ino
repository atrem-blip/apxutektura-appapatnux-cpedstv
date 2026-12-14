// Задача 2: два датчика, разные уровни питания и разные частоты опроса
// A — аналоговый (A0, 5 В), опрос 2 Гц (500 мс)
// B — цифровой (D2, 3.3 В), опрос 20 Гц (50 мс), подключение прямое

const int PIN_B   = 2;   // цифровой датчик B
const int PIN_BUZ = 8;   // зуммер
const unsigned long PERIOD_A = 500;  // 2 Гц
const unsigned long PERIOD_B = 50;   // 20 Гц

unsigned long tA = 0, tB = 0;
int lastAlarmB = 0;
unsigned long alarmSince = 0;   // когда началась текущая непрерывная тревога B
bool alarmActive = false;

void setup() {
  Serial.begin(9600);
  pinMode(PIN_B, INPUT);          // подтяжку можно включить внутри: INPUT_PULLUP
                                  // — по условию линия «висит» на 3.3 В через подтяжку,
                                  // тогда внешняя подтяжка не нужна
  pinMode(PIN_BUZ, OUTPUT);
  Serial.println("time_ms,raw_a,voltage_a,alarm_b,sensor_a_ok");
}

void loop() {
  unsigned long now = millis();

  // ---- Канал B: 20 Гц, независимо от канала A ----
  if (now - tB >= PERIOD_B) {
    tB = now;
    int b = digitalRead(PIN_B);          // 1 = тревога (высокий уровень)
    if (b != lastAlarmB) {               // фиксируем момент начала тревоги
      if (b) alarmSince = now;
      alarmActive = (b != 0);
    }
    lastAlarmB = b;
    digitalWrite(PIN_BUZ, b ? HIGH : LOW);
    // Отличие «залипшего» B: тревога держится непрерывно дольше разумного времени.
    // Это диагностируем, но тревогу при этом продолжаем писать честно:
    if (alarmActive && now - alarmSince > 15000) {
      // линия B «висит» на 3.3 В — вероятен отказ датчика B, а не реальная тревога
    }
  }

  // ---- Канал A: 2 Гц ----
  if (now - tA >= PERIOD_A) {
    tA = now;
    int   raw = analogRead(A0);
    float v   = raw * 5.0 / 1023.0;
    bool  ok  = (raw > 5 && raw < 1018);   // обрыв/КЗ канала A

    Serial.print(now);        Serial.print(",");
    Serial.print(raw);        Serial.print(",");
    Serial.print(v, 3);       Serial.print(",");
    Serial.print(lastAlarmB); Serial.print(",");
    Serial.println(ok ? 1 : 0);
  }
}

