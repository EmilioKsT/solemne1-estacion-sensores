/* PROGRAMA INTEGRADO ACTUAL  -  copia exacta del que esta cargado en la placa
   y del que aparece en la seccion 8 del informe.
   Guardado como respaldo: si algo sale mal al probar otro sketch, sube este
   archivo y todo vuelve a quedar como estaba. */

#include <PulseSensorPlayground.h>
#include <Wire.h>
#include <BH1750.h>
#include <DHT.h>

// =====================================================
//                  CONFIGURACION PINES
// =====================================================

// --- Sensor de pulso ---
const int PIN_PULSO = A0;
const int UMBRAL = 525;

// --- Sensor ultrasonico ---
const int PIN_TRIGGER = 7;
const int PIN_ECHO = 8;

// --- DHT11 ---
#define DHT_PIN 4
#define DHT_TYPE DHT11

// --- Sensor movimiento ---
const int PIN_PIR = 9;

// --- BH1750 ---
// SDA -> A4
// SCL -> A5


// =====================================================
//                       OBJETOS
// =====================================================

PulseSensorPlayground pulseSensor;
BH1750 lightMeter;
DHT dht(DHT_PIN, DHT_TYPE);


// =====================================================
//                      VARIABLES
// =====================================================

// Pulso
int bpm = 0;

// Distancia
float distanciaCm = 0;

// Luz
float lux = 0;

// DHT11
float temperatura = 0;
float humedad = 0;

// Movimiento
int movimiento = 0;


// =====================================================
//                    TEMPORIZADORES
// =====================================================

unsigned long ultimaLecturaLuz = 0;
unsigned long ultimaLecturaDHT = 0;
unsigned long ultimoRegistro = 0;

// BH1750: actualizar cada 500 ms
const unsigned long INTERVALO_LUZ = 500;

// DHT11: actualizar cada 2000 ms
const unsigned long INTERVALO_DHT = 2000;

// CSV: una fila cada 1000 ms = 1 Hz
const unsigned long INTERVALO_REGISTRO = 1000;


// =====================================================
//                         SETUP
// =====================================================

void setup() {

  Serial.begin(115200);


  // ---------------------------------------------------
  // SENSOR DE PULSO
  // ---------------------------------------------------

  pulseSensor.analogInput(PIN_PULSO);
  pulseSensor.setThreshold(UMBRAL);

  pulseSensor.begin();


  // ---------------------------------------------------
  // SENSOR ULTRASONICO
  // ---------------------------------------------------

  pinMode(PIN_TRIGGER, OUTPUT);
  pinMode(PIN_ECHO, INPUT);

  digitalWrite(PIN_TRIGGER, LOW);


  // ---------------------------------------------------
  // DHT11
  // ---------------------------------------------------

  dht.begin();


  // ---------------------------------------------------
  // SENSOR MOVIMIENTO
  // ---------------------------------------------------

  pinMode(PIN_PIR, INPUT);


  // ---------------------------------------------------
  // BH1750
  // ---------------------------------------------------

  Wire.begin();
  lightMeter.begin();


  // ---------------------------------------------------
  // ESPERAR ESTABILIZACION
  // ---------------------------------------------------

  delay(3000);


  // ===================================================
  // PRIMERA FILA DEL CSV
  // ===================================================

  Serial.println(
    "tiempo_s,bpm,distancia_cm,lux,temperatura_c,humedad_pct,movimiento"
  );

  // El tiempo de adquisición comienza después del setup.
  ultimoRegistro = millis();
}


// =====================================================
//                         LOOP
// =====================================================

void loop() {

  unsigned long ahora = millis();


  // ===================================================
  // 1. SENSOR DE PULSO
  //
  // Se revisa continuamente porque necesita una
  // frecuencia de muestreo mucho mayor que 1 Hz.
  // ===================================================

  if (pulseSensor.sawStartOfBeat()) {

    int nuevoBPM = pulseSensor.getBeatsPerMinute();

    // Evita almacenar valores evidentemente absurdos.
    if (nuevoBPM > 0) {
      bpm = nuevoBPM;
    }
  }


  // ===================================================
  // 2. BH1750
  // ===================================================

  if (ahora - ultimaLecturaLuz >= INTERVALO_LUZ) {

    float nuevaLux = lightMeter.readLightLevel();

    if (nuevaLux >= 0) {
      lux = nuevaLux;
    }

    ultimaLecturaLuz = ahora;
  }


  // ===================================================
  // 3. DHT11
  // ===================================================

  if (ahora - ultimaLecturaDHT >= INTERVALO_DHT) {

    float nuevaHumedad = dht.readHumidity();
    float nuevaTemperatura = dht.readTemperature();

    if (!isnan(nuevaHumedad) &&
        !isnan(nuevaTemperatura)) {

      humedad = nuevaHumedad;
      temperatura = nuevaTemperatura;
    }

    ultimaLecturaDHT = ahora;
  }


  // ===================================================
  // 4. REGISTRO CSV A 1 Hz
  // ===================================================

  if (ahora - ultimoRegistro >= INTERVALO_REGISTRO) {

    // Evita acumulacion de error temporal
    ultimoRegistro += INTERVALO_REGISTRO;


    // -------------------------------------------------
    // SENSOR ULTRASONICO
    // -------------------------------------------------

    digitalWrite(PIN_TRIGGER, LOW);
    delayMicroseconds(2);

    digitalWrite(PIN_TRIGGER, HIGH);
    delayMicroseconds(10);

    digitalWrite(PIN_TRIGGER, LOW);

    unsigned long duracion =
      pulseIn(PIN_ECHO, HIGH, 30000);

    if (duracion > 0) {

      distanciaCm =
        duracion * 0.0343 / 2.0;

    } else {

      distanciaCm = -1;
    }


    // -------------------------------------------------
    // MOVIMIENTO
    // -------------------------------------------------

    movimiento = digitalRead(PIN_PIR);


    // -------------------------------------------------
    // TIEMPO
    // -------------------------------------------------

    float tiempo_s =
      ahora / 1000.0;


    // =================================================
    // FILA CSV
    // =================================================

    Serial.print(tiempo_s, 3);
    Serial.print(",");

    Serial.print(bpm);
    Serial.print(",");

    Serial.print(distanciaCm, 1);
    Serial.print(",");

    Serial.print(lux, 1);
    Serial.print(",");

    Serial.print(temperatura, 1);
    Serial.print(",");

    Serial.print(humedad, 1);
    Serial.print(",");

    Serial.println(movimiento);
  }
}
